"""Duplicate Detection Agent service (Milestone 2.5).

Uses semantic similarity via ChromaDB + SentenceTransformers to find
historically similar bug reports and flag potential duplicates.

A candidate is marked as a duplicate when its cosine similarity score
(converted from ChromaDB L2 distance) meets or exceeds the threshold.

Original bug data is never modified; results are stored separately.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.services.schemas import (
    DuplicateCandidate,
    DuplicateDetectionRequest,
    DuplicateDetectionResponse,
)
from pathlib import Path
import csv
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")

from backend.services.knowledge_base import search_similar_bugs
_resolution_cache: Optional[Dict[str, str]] = None


def _load_resolutions() -> Dict[str, str]:
    global _resolution_cache
    if _resolution_cache is not None:
        return _resolution_cache
    result: Dict[str, str] = {}
    try:
        with open(CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                bid = (row.get("bug_id") or "").strip()
                res = (row.get("resolution") or "").strip()
                if bid and res:
                    result[bid] = res
    except Exception:
        pass
    _resolution_cache = result
    return result


def _l2_to_cosine(distance: float) -> float:
    """Convert ChromaDB squared-L2 distance to cosine similarity in [0, 1].

    ChromaDB stores normalized embeddings and returns squared L2 distance:
        ||a - b||^2 = 2 - 2 * cos(a, b)
    Therefore:
        cosine_similarity = 1 - distance / 2
    Empirically verified: sq_err = 0.000000 across all live ChromaDB hits.
    Clamped to [0, 1].
    """
    return max(0.0, min(1.0, 1.0 - distance / 2.0))


class DuplicateDetectionAgent:
    """Finds similar historical bug reports using semantic search."""

    def analyze(self, request: DuplicateDetectionRequest) -> DuplicateDetectionResponse:
        """Run duplicate detection for a bug report."""
        bug_id = request.bug_id or str(uuid.uuid4())

        query_parts = [p for p in (request.title, request.description,
                                   request.error_log, request.stack_trace) if p.strip()]
        query = " ".join(query_parts).strip()

        if not query:
            response = DuplicateDetectionResponse(
                bug_id=bug_id,
                is_duplicate=False,
                duplicate_count=0,
                candidates=[],
                similarity_threshold=request.similarity_threshold,
                analysis_status="insufficient_data",
                storage_status="retained_in_memory",
                overall_classification="New/Unmatched",
                reasoning="Insufficient input to build a search query.",
            )
            response.storage_status = self.store_result(response)
            return response

        try:
            raw_results = search_similar_bugs(query, top_k=request.top_k)
        except Exception:
            raw_results = []

        resolutions = _load_resolutions()
        candidates: List[DuplicateCandidate] = []
        for hit in raw_results:
            score = _l2_to_cosine(hit.get("distance", 2.0))
            hit_bug_id = str(hit.get("bug_id", ""))
            component = hit.get("component") or None
            if score >= request.similarity_threshold:
                classification = "Potential Duplicate"
            elif score >= 0.60:
                classification = "Related Issue"
            else:
                classification = "New/Unmatched"
            hist_res = resolutions.get(hit_bug_id.strip()) if hit_bug_id else None
            explanation = (
                f"Semantic similarity score {score:.4f} (cosine, converted from squared-L2 distance). "
                f"Component agreement: {component or 'unknown'}. "
                f"Historical resolution status: {hist_res or 'not available'}. "
                "Semantic similarity alone does not confirm an actual duplicate."
            )
            candidates.append(DuplicateCandidate(
                bug_id=hit_bug_id,
                description=str(hit.get("description", "")),
                similarity_score=round(score, 4),
                severity=hit.get("severity") or None,
                priority=hit.get("priority") or None,
                component=component,
                project=hit.get("project") or None,
                is_duplicate=score >= request.similarity_threshold,
                classification=classification,
                match_explanation=explanation,
                historical_resolution=hist_res,
            ))

        # Determine predicted component: prefer request, then BugContext.
        predicted_component = request.predicted_component
        if not predicted_component:
            try:
                from backend.services.orchestration_service import OrchestrationService
                ctx = OrchestrationService().get_context(bug_id)
                if ctx is not None and ctx.triage is not None:
                    predicted_component = ctx.triage.affected_component
            except Exception:
                predicted_component = None

        candidates.sort(key=lambda c: (0 if (predicted_component and c.component == predicted_component) else 1, -c.similarity_score))
        duplicates = [c for c in candidates if c.is_duplicate]
        if duplicates:
            overall = "Potential Duplicate Found"
        elif any(c.classification == "Related Issue" for c in candidates):
            overall = "Related Issues Found"
        else:
            overall = "New/Unmatched"

        response = DuplicateDetectionResponse(
            bug_id=bug_id,
            is_duplicate=len(duplicates) > 0,
            duplicate_count=len(duplicates),
            candidates=candidates,
            similarity_threshold=request.similarity_threshold,
            analysis_status="completed",
            storage_status="retained_in_memory",
            overall_classification=overall,
            reasoning=f"Found {len(duplicates)} potential duplicate(s) and {sum(1 for c in candidates if c.classification=='Related Issue')} related issue(s) out of {len(candidates)} candidates. Semantic similarity does not confirm actual duplication.",
        )
        response.storage_status = self.store_result(response)
        return response

    def store_result(self, result: DuplicateDetectionResponse) -> str:
        """Persist result in MongoDB or in-memory fallback."""
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["duplicate_detection_results"]
                doc = result.model_dump()
                doc["stored_at"] = datetime.now(timezone.utc).isoformat()
                coll.insert_one(doc)
                return "stored_in_mongodb"
        except Exception:
            pass

        if not hasattr(DuplicateDetectionAgent, "_local_results"):
            DuplicateDetectionAgent._local_results: List[DuplicateDetectionResponse] = []
        DuplicateDetectionAgent._local_results.append(result)
        print("WARNING: MongoDB unavailable. Duplicate detection result retained in memory (will not persist across restarts).")
        return "retained_in_memory"

    @classmethod
    def get_stored_result(cls, bug_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a stored duplicate detection result by bug_id."""
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["duplicate_detection_results"]
                doc = coll.find_one({"bug_id": bug_id}, {"_id": 0})
                if doc is not None:
                    return doc
        except Exception:
            pass

        local = getattr(cls, "_local_results", [])
        for item in local:
            if getattr(item, "bug_id", None) == bug_id:
                return item.model_dump() if hasattr(item, "model_dump") else item
        return None
