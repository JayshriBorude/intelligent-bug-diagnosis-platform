
# Root Cause Agent service (Milestone 3.1)
# Provides RAG-based root cause analysis for bug reports.
# Retrieves relevant historical defects from ChromaDB.
# Enriches with resolution data from bugs_final.csv.
# Generates deterministic, evidence-based root cause hypotheses.
# Calculates transparent heuristic confidence scores.
# All extraction is deterministic. No files are executed.
# No values are invented -- missing fields remain null.
# Original bug data is never modified; root cause results are stored
# separately in MongoDB (or in-memory fallback).

from __future__ import annotations

import csv
import os
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")
from typing import Any, Dict, List, Optional, Tuple

from backend.services.schemas import (
    RootCauseRequest,
    RootCauseResponse,
    RootCauseHypothesis,
    SupportingEvidence,
)
from backend.services.knowledge_base import search_similar_bugs

# Project root (backend/services/ -> project root)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = PROJECT_ROOT / "data" / "processed" / "bugs_final.csv"

# Safety limits
MAX_LOG_CHARS = 50000


# Canonical exception types for matching
CANONICAL_EXCEPTION_TYPES = [
    "NullPointerException",
    "NullReferenceException",
    "TypeError",
    "ValueError",
    "IndexError",
    "AttributeError",
    "RuntimeError",
    "ImportError",
    "ConnectionError",
    "DatabaseError",
    "TimeoutError"
]

# Load historical resolutions from CSV (read-only, initialized once)
_resolution_map: Optional[Dict[str, str]] = None
_csv_columns: Optional[List[str]] = None
def _load_resolutions():
    global _resolution_map, _csv_columns
    if _resolution_map is not None:
        return _resolution_map
    _resolution_map = {}
    _csv_columns = []
    try:
        with open(CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            _csv_columns = reader.fieldnames or []
            for row in reader:
                bug_id = row.get("bug_id")
                resolution = row.get("resolution")
                if bug_id and resolution and resolution.strip():
                    _resolution_map[bug_id.strip()] = resolution.strip()
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return _resolution_map

# Confidence computation helpers

def _clamp(value: float, lo: float = 0.05, hi: float = 0.95) -> float:
    return max(lo, min(hi, value))

def _similarity_relevance(distance: float) -> float:
    similarity = 1.0 - distance
    if similarity >= 0.5:
        return 1.0
    if similarity >= 0.0:
        return 0.7
    if similarity >= -0.5:
        return 0.4
    return 0.1

def _component_agreement(retrieved: List[Dict[str, Any]], predicted_component: Optional[str]) -> float:
    if not retrieved or not predicted_component:
        return 0.0
    matches = sum(1 for r in retrieved if r.get("component") == predicted_component)
    return matches / len(retrieved)

def _exception_agreement(retrieved: List[Dict[str, Any]], detected_exception: Optional[str]) -> float:
    if not retrieved or not detected_exception:
        return 0.0
    matches = 0
    for r in retrieved:
        desc = (r.get("description") or "").lower()
        if detected_exception.lower() in desc:
            matches += 1
    return matches / len(retrieved)

def _record_agreement(retrieved: List[Dict[str, Any]]) -> float:
    if not retrieved:
        return 0.0
    from collections import Counter
    components = [r.get("component") for r in retrieved if r.get("component")]
    if not components:
        return 0.0
    most_common_count = Counter(components).most_common(1)[0][1]
    return most_common_count / len(retrieved)

def _resolution_consistency(retrieved: List[Dict[str, Any]], resolution_map: Dict[str, str]) -> float:
    resolutions = []
    for r in retrieved:
        bid = r.get("bug_id")
        res = resolution_map.get(bid) if bid else None
        if res:
            resolutions.append(res)
    if not resolutions:
        return 0.0
    if len(set(resolutions)) == 1:
        return 1.0
    return _clamp(0.5 / len(resolutions))

def _compute_confidence(
    retrieved: List[Dict[str, Any]],
    distance: float,
    predicted_component: Optional[str],
    detected_exception: Optional[str],
    resolution_map: Dict[str, str],
) -> float:
    """Heuristic extraction completeness score (not a calibrated probability)."""
    sim = _similarity_relevance(distance)
    comp = _component_agreement(retrieved, predicted_component)
    exc = _exception_agreement(retrieved, detected_exception)
    rec = _record_agreement(retrieved)
    res = _resolution_consistency(retrieved, resolution_map)
    overall = 0.30 * sim + 0.25 * comp + 0.20 * exc + 0.15 * rec + 0.10 * res
    return _clamp(overall)

# Hypothesis generation

def _generate_hypotheses(
    retrieved: List[Dict[str, Any]],
    predicted_component: Optional[str],
    detected_exception: Optional[str],
    resolution_map: Dict[str, str],
) -> List[Dict[str, Any]]:
    hypotheses = []
    comp_matches = [r for r in retrieved if r.get("component") == predicted_component] if predicted_component else []
    if len(comp_matches) >= 2:
        comp = comp_matches[0].get("component") or ""
        exc = detected_exception or "unknown"
        hypotheses.append({
            "hypothesis_id": "H1",
            "cause_description": "Recurring defect pattern in " + comp + " related to " + exc + ".",
            "confidence_score": 0.75,
            "supporting_evidence_ids": [r.get("bug_id") for r in comp_matches],
            "reasoning": "Multiple historical records share component and exception pattern.",
        })
    # Resolution-based hypothesis (only if resolution is descriptive, not a status label)
    status_labels = {"fixed", "duplicate", "incomplete", "worksforme", "wontfix", "invalid", "notabug", "wontfix"}
    resolutions = []
    for r in retrieved:
        bid = r.get("bug_id")
        res = resolution_map.get(str(bid).strip()) if bid else None
        if res and res.strip().lower() not in status_labels:
            resolutions.append((bid, res))
    if resolutions:
        from collections import Counter as _Counter
        res_counts = _Counter(r[1] for r in resolutions)
        top_res, top_n = res_counts.most_common(1)[0]
        hypotheses.append({
            "hypothesis_id": "H" + str(len(hypotheses) + 1),
            "cause_description": "Historical resolutions indicate: " + top_res,
            "confidence_score": min(0.9, 0.5 + 0.1 * top_n),
            "supporting_evidence_ids": [r[0] for r in resolutions if r[1] == top_res],
            "reasoning": "Resolution text from " + str(top_n) + " of " + str(len(resolutions)) + " retrieved records.",
        })
    # Ingested knowledge-base root cause hypothesis (only if root_cause metadata is present)
    ingested_rcs = []
    for r in retrieved:
        rc = r.get("root_cause")
        if rc and str(rc).strip():
            ingested_rcs.append((r.get("bug_id"), str(rc).strip()))
    if ingested_rcs:
        from collections import Counter as _Counter
        rc_counts = _Counter(r[1] for r in ingested_rcs)
        top_rc, top_n = rc_counts.most_common(1)[0]
        hypotheses.append({
            "hypothesis_id": "H" + str(len(hypotheses) + 1),
            "cause_description": "Ingested knowledge base indicates: " + top_rc,
            "confidence_score": min(0.85, 0.4 + 0.1 * top_n),
            "supporting_evidence_ids": [r[0] for r in ingested_rcs if r[1] == top_rc],
            "reasoning": "Root cause from " + str(top_n) + " of " + str(len(ingested_rcs)) + " ingested knowledge record(s). Historical root cause is evidence, not a confirmed diagnosis for the current bug.",
        })
    # Ingested knowledge-base resolution hypothesis
    ingested_res = []
    for r in retrieved:
        res = r.get("resolution")
        if res and str(res).strip():
            ingested_res.append((r.get("bug_id"), str(res).strip()))
    if ingested_res:
        from collections import Counter as _Counter
        res_counts = _Counter(r[1] for r in ingested_res)
        top_res, top_n = res_counts.most_common(1)[0]
        hypotheses.append({
            "hypothesis_id": "H" + str(len(hypotheses) + 1),
            "cause_description": "Ingested knowledge base resolution: " + top_res,
            "confidence_score": min(0.8, 0.35 + 0.1 * top_n),
            "supporting_evidence_ids": [r[0] for r in ingested_res if r[1] == top_res],
            "reasoning": "Resolution text from " + str(top_n) + " of " + str(len(ingested_res)) + " ingested knowledge record(s). Historical fix is evidence, not a guaranteed fix for the current bug.",
        })


    if not hypotheses:
        hypotheses.append({
            "hypothesis_id": "H1",
            "cause_description": "Insufficient evidence to determine a specific root cause.",
            "confidence_score": 0.05,
            "supporting_evidence_ids": [r.get("bug_id") for r in retrieved],
            "reasoning": "No recurring component/exception pattern found in retrieved records.",
        })
    return hypotheses


# ---------------------------------------------------------------------------
# Root Cause Agent
# ---------------------------------------------------------------------------

class RootCauseAgent:
    """RAG-based root cause analysis using historical ChromaDB records."""

    def __init__(self) -> None:
        self._collection = None

    def analyze(self, request: RootCauseRequest) -> RootCauseResponse:
        bug_id = request.bug_id or str(uuid.uuid4())

        title = (request.title or "").strip()
        description = (request.description or "").strip()
        error_log = (request.error_log or "").strip()
        stack_trace = (request.stack_trace or "").strip()

        # Reuse triage/log-analysis results via BugContext when available.
        triage = None
        log_analysis = None
        try:
            from backend.services.orchestration_service import OrchestrationService
            ctx = OrchestrationService().get_context(bug_id)
            if ctx is not None:
                triage = ctx.triage
                log_analysis = ctx.log_analysis
                if not title and ctx.title:
                    title = ctx.title or ""
                if not description and ctx.description:
                    description = ctx.description or ""
                if not error_log and ctx.error_log:
                    error_log = ctx.error_log or ""
                if not stack_trace and ctx.stack_trace:
                    stack_trace = ctx.stack_trace or ""
        except Exception:
            pass

        predicted_component = triage.affected_component if triage is not None else None
        detected_exception = log_analysis.exception_type if log_analysis is not None else None
        error_message = (log_analysis.error_message if log_analysis is not None else None) or (error_log or None)

        # Build retrieval query from available evidence.
        query_parts = [p for p in (title, description, predicted_component or "",
                                   detected_exception or "", error_message or "") if p and p.strip()]
        query = " ".join(query_parts).strip()

        resolution_map = _load_resolutions()

        if not query:
            response = RootCauseResponse(
                bug_id=bug_id,
                status="insufficient_data",
                root_cause_hypotheses=[],
                confidence_score=0.0,
                supporting_evidence=[],
                historical_bug_references=[],
                reasoning="Insufficient input to build a retrieval query.",
                limitations="No bug description or evidence available; cannot retrieve historical records.",
                storage_status="retained_in_memory",
            )
            response.storage_status = self.store_result(response)
            return response

        # Retrieve historical records.
        try:
            retrieved = search_similar_bugs(query, top_k=request.top_k) or []
        except Exception:
            retrieved = []

        if not retrieved:
            response = RootCauseResponse(
                bug_id=bug_id,
                status="insufficient_data",
                root_cause_hypotheses=[],
                confidence_score=0.0,
                supporting_evidence=[],
                historical_bug_references=[],
                reasoning="No historical records retrieved from ChromaDB.",
                limitations="ChromaDB returned no results or retrieval failed; cannot generate hypotheses.",
                storage_status="retained_in_memory",
            )
            response.storage_status = self.store_result(response)
            return response

        # Build supporting evidence.
        evidence: List[SupportingEvidence] = []
        for r in retrieved:
            bid = r.get("bug_id")
            resolution = resolution_map.get(str(bid).strip()) if bid else None
            # Prefer ingested resolution metadata when CSV lookup is unavailable.
            if resolution is None:
                resolution = r.get("resolution") or r.get("resolution_status")
            evidence.append(SupportingEvidence(
                historical_bug_id=str(bid or ""),
                description_snippet=(r.get("description") or "")[:300],
                affected_component=r.get("component"),
                severity=r.get("severity"),
                priority=r.get("priority"),
                distance=float(r.get("distance", 0.0)),
                previous_resolution=resolution,
                source_project=r.get("project") or r.get("source_project"),
                historical_root_cause=r.get("root_cause"),
                historical_resolution_text=r.get("resolution"),
            ))

        hypotheses_raw = _generate_hypotheses(retrieved, predicted_component, detected_exception, resolution_map)
        hypotheses = [
            RootCauseHypothesis(
                hypothesis_id=h["hypothesis_id"],
                cause_description=h["cause_description"],
                confidence_score=float(h["confidence_score"]),
                supporting_evidence_ids=h["supporting_evidence_ids"],
                reasoning=h["reasoning"],
            )
            for h in hypotheses_raw
        ]

        distance = float(retrieved[0].get("distance", 0.0)) if retrieved else 0.0
        confidence = _compute_confidence(retrieved, distance, predicted_component, detected_exception, resolution_map)

        if confidence >= 0.5:
            status = "completed"
        elif confidence >= 0.25:
            status = "partial"
        else:
            status = "insufficient_data"

        reasoning = (
            f"Retrieved {len(retrieved)} historical records. "
            f"Predicted component: {predicted_component or 'unknown'}. "
            f"Detected exception: {detected_exception or 'none'}. "
            f"Overall confidence: {confidence:.2f}."
        )
        limitations = (
            "Heuristic confidence is not a calibrated probability. "
            "Historical records lack structured exception types/stack traces; "
            "exception matching is inferred from description text only. "
            "No LLM or fabricated root causes were used."
        )

        response = RootCauseResponse(
            bug_id=bug_id,
            status=status,
            root_cause_hypotheses=hypotheses,
            confidence_score=confidence,
            supporting_evidence=evidence,
            historical_bug_references=[str(r.get("bug_id")) for r in retrieved if r.get("bug_id")],
            reasoning=reasoning,
            limitations=limitations,
            storage_status="retained_in_memory",
        )
        response.storage_status = self.store_result(response)
        return response

    def store_result(self, result: RootCauseResponse) -> str:
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["root_cause_results"]
                doc = result.model_dump()
                doc["stored_at"] = datetime.now(timezone.utc).isoformat()
                coll.insert_one(doc)
                return "stored_in_mongodb"
        except Exception:
            pass
        if not hasattr(RootCauseAgent, "_local_results"):
            RootCauseAgent._local_results = []  # type: ignore[attr-defined]
        RootCauseAgent._local_results.append(result)  # type: ignore[attr-defined]
        print("WARNING: MongoDB unavailable. Root cause result retained in memory (will not persist across restarts).")
        return "retained_in_memory"

    @classmethod
    def get_stored_result(cls, bug_id: str) -> Optional[Dict[str, Any]]:
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["root_cause_results"]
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