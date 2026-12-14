"""Remediation Agent (Milestone 3.3).

Generates actionable technical fix recommendations using historical
ChromaDB records, upstream agent outputs, and general best practices.
No LLM, no fabricated code patches.
"""

from __future__ import annotations

import csv
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")
from typing import Any, Dict, List, Optional

from backend.services.schemas import (
    RemediationRecommendation,
    RemediationRequest,
    RemediationResponse,
)
from backend.services.knowledge_base import search_similar_bugs
from backend.services.duplicate_detection_agent import _l2_to_cosine

CSV_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "bugs_final.csv"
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


class RemediationAgent:
    def __init__(self) -> None:
        pass

    def analyze(self, request: RemediationRequest) -> RemediationResponse:
        bug_id = request.bug_id or str(uuid.uuid4())

        # Reuse upstream agent outputs via BugContext when available.
        triage = None
        log_analysis = None
        root_cause = None
        duplicate = None
        try:
            from backend.services.orchestration_service import OrchestrationService
            ctx = OrchestrationService().get_context(bug_id)
            if ctx is not None:
                triage = ctx.triage
                log_analysis = ctx.log_analysis
                root_cause = ctx.root_cause
                duplicate = ctx.duplicate_detection
        except Exception:
            pass

        title = (request.title or "").strip()
        description = (request.description or "").strip()
        error_log = (request.error_log or "").strip()
        stack_trace = (request.stack_trace or "").strip()

        predicted_component = triage.affected_component if triage is not None else None
        detected_exception = log_analysis.exception_type if log_analysis is not None else None
        error_message = (log_analysis.error_message if log_analysis is not None else None) or (error_log or None)

        query_parts = [p for p in (title, description, predicted_component or "",
                                   detected_exception or "", error_message or "") if p and p.strip()]
        query = " ".join(query_parts).strip()

        resolutions = _load_resolutions()

        # Retrieve historical records.
        retrieved = []
        if query:
            try:
                retrieved = search_similar_bugs(query, top_k=request.top_k) or []
            except Exception:
                retrieved = []

        recommendations: List[RemediationRecommendation] = []

        # Choose best historical record: prefer component agreement.
        best = None
        for r in retrieved:
            if predicted_component and r.get("component") == predicted_component:
                best = r
                break
        if best is None and retrieved:
            best = retrieved[0]
        if best is not None:
            top = best
            score = _l2_to_cosine(top.get("distance", 2.0))
            comp = top.get("component") or predicted_component
            hist_bug = str(top.get("bug_id", ""))
            hist_res = resolutions.get(hist_bug.strip()) if hist_bug else None
            evidence_sources = ["historical"]
            supporting = [f"Historical bug {hist_bug} (similarity {score:.4f})"]
            if hist_res:
                supporting.append(f"Historical resolution status: {hist_res} (status only, not a fix description)")
            # If similarity is weak, label as general debugging.
            weak = score < 0.60
            if weak:
                evidence_sources = ["best_practice", "agent_reasoning"]
            steps = [
                f"Inspect the {comp or 'affected'} component for connection/session handling issues.",
                "Reproduce the failure using the reported error log and stack trace.",
                "Compare current code path with the historical bug record if applicable.",
            ]
            conf = 0.35 * score + 0.25 * (1.0 if comp and predicted_component and comp == predicted_component else 0.5) + 0.20 * (0.8 if not weak else 0.4) + 0.10 * 0.5 + 0.10 * (0.5 if hist_res else 0.0)
            conf = max(0.05, min(0.95, conf))
            recommendations.append(RemediationRecommendation(
                recommendation_id="R1",
                title="Investigate database connection failure" if (predicted_component or "").lower().find("database") >= 0 else "Investigate historical similar defect",
                action_steps=steps,
                related_component=comp,
                evidence_sources=evidence_sources,
                supporting_evidence=supporting,
                confidence_score=round(conf, 4),
                reasoning="Based on semantic similarity to a historical defect; similarity alone does not confirm root cause." if not weak else "Historical evidence is weak; recommendation is general debugging guidance.",
                recommendation_type="debugging",
                status="proposed",
            ))

        # Recommendation 1b: ingested knowledge-base historical fix (if resolution text available).
        ingested_fixes = []
        for r in retrieved:
            res = r.get("resolution")
            rc = r.get("root_cause")
            if res and str(res).strip():
                ingested_fixes.append((r.get("bug_id"), str(res).strip(), str(rc or "").strip()))
        if ingested_fixes:
            top_bid, top_res, top_rc = ingested_fixes[0]
            steps = [
                "Review the historical fix from the ingested knowledge record.",
                "Adapt the fix to the current codebase and verify applicability.",
                "Add regression tests covering the resolved scenario.",
            ]
            if top_rc:
                steps.insert(0, f"Consider historical root cause: {top_rc}")
            conf = 0.35 * 0.5 + 0.25 * 0.6 + 0.20 * (0.7 if top_res else 0.4) + 0.10 * 0.5 + 0.10 * 0.5
            conf = max(0.05, min(0.95, conf))
            recommendations.append(RemediationRecommendation(
                recommendation_id="R1b",
                title="Apply historical fix from knowledge base",
                action_steps=steps,
                related_component=predicted_component,
                evidence_sources=["historical"],
                supporting_evidence=[f"Historical fix from bug {top_bid}: {top_res} (historical evidence, not a guaranteed fix)"],
                confidence_score=round(conf, 4),
                reasoning="Historical resolution text from an ingested knowledge record; fix may not apply directly to the current bug.",
                recommendation_type="fix",
                status="proposed",
            ))
        if detected_exception:
            steps = [
                f"Add guard checks and validation for inputs that trigger {detected_exception}.",
                "Wrap risky operations in try/except with specific exception handling.",
                "Log the exception with sufficient context for diagnosis.",
            ]
            conf = 0.35 * 0.5 + 0.25 * 0.6 + 0.20 * 0.7 + 0.10 * 0.6 + 0.10 * 0.0
            conf = max(0.05, min(0.95, conf))
            recommendations.append(RemediationRecommendation(
                recommendation_id="R2",
                title=f"Handle {detected_exception} safely",
                action_steps=steps,
                related_component=predicted_component,
                evidence_sources=["best_practice", "agent_reasoning"],
                supporting_evidence=["Detected exception type from log analysis."],
                confidence_score=round(conf, 4),
                reasoning="General best-practice guidance derived from detected exception; not a confirmed fix.",
                recommendation_type="fix",
                status="proposed",
            ))

        # Recommendation 3: root-cause-driven preventive (if hypotheses exist).
        if root_cause is not None and getattr(root_cause, "root_cause_hypotheses", None):
            hyps = root_cause.root_cause_hypotheses
            hyp_desc = hyps[0].cause_description if hasattr(hyps[0], "cause_description") else str(hyps[0])
            steps = [
                "Review the suspected root cause area identified by the Root Cause Agent.",
                "Add regression tests covering the failing scenario.",
                "Monitor for recurrence after deploying the fix.",
            ]
            conf = 0.35 * 0.5 + 0.25 * 0.6 + 0.20 * 0.6 + 0.10 * 0.7 + 0.10 * 0.0
            conf = max(0.05, min(0.95, conf))
            recommendations.append(RemediationRecommendation(
                recommendation_id="R3",
                title="Address suspected root cause and prevent recurrence",
                action_steps=steps,
                related_component=predicted_component,
                evidence_sources=["agent_reasoning"],
                supporting_evidence=[f"Root cause hypothesis: {hyp_desc}"],
                confidence_score=round(conf, 4),
                reasoning="Derived from Root Cause Agent hypothesis; hypothesis is heuristic, not confirmed.",
                recommendation_type="preventive",
                status="proposed",
            ))

        # Recommendation 4: duplicate-aware (if duplicate matches).
        if duplicate is not None and getattr(duplicate, "candidates", None):
            dup_ids = [c.bug_id for c in duplicate.candidates[:3]]
            steps = [
                "Review the duplicate/related historical records for prior resolution approaches.",
                "Confirm whether the same fix applies to the current bug before reusing it.",
            ]
            conf = 0.35 * 0.4 + 0.25 * 0.5 + 0.20 * 0.6 + 0.10 * 0.5 + 0.10 * 0.3
            conf = max(0.05, min(0.95, conf))
            recommendations.append(RemediationRecommendation(
                recommendation_id="R4",
                title="Leverage related historical defects",
                action_steps=steps,
                related_component=predicted_component,
                evidence_sources=["historical"],
                supporting_evidence=[f"Related historical bug IDs: {', '.join(dup_ids)}"],
                confidence_score=round(conf, 4),
                reasoning="Historical resolution statuses are not technical fix descriptions; verify applicability.",
                recommendation_type="fix",
                status="proposed",
            ))

        # Overall status.
        if not recommendations:
            overall_status = "insufficient_evidence"
            overall_conf = 0.0
        elif len(recommendations) >= 2:
            overall_status = "completed"
            overall_conf = max(r.confidence_score for r in recommendations)
        else:
            overall_status = "partial"
            overall_conf = recommendations[0].confidence_score if recommendations else 0.0
        overall_conf = max(0.05, min(0.95, overall_conf)) if recommendations else 0.0

        reasoning = (
            f"Generated {len(recommendations)} recommendation(s) from available evidence. "
            "Historical resolution statuses are not technical fix descriptions. "
            "Confidence scores are heuristic and not calibrated probabilities."
        )
        limitations = (
            "No fabricated code patches or exact code changes were generated. "
            "Historical records lack structured fix descriptions; recommendations are actionable guidance only."
        )

        response = RemediationResponse(
            bug_id=bug_id,
            recommendations=recommendations,
            overall_status=overall_status,
            confidence_score=overall_conf,
            reasoning=reasoning,
            limitations=limitations,
            storage_status="retained_in_memory",
        )
        response.storage_status = self.store_result(response)
        return response

    def store_result(self, result: RemediationResponse) -> str:
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["remediation_results"]
                doc = result.model_dump()
                doc["stored_at"] = datetime.now(timezone.utc).isoformat()
                coll.insert_one(doc)
                return "stored_in_mongodb"
        except Exception:
            pass
        if not hasattr(RemediationAgent, "_local_results"):
            RemediationAgent._local_results = []  # type: ignore[attr-defined]
        RemediationAgent._local_results.append(result)  # type: ignore[attr-defined]
        print("WARNING: MongoDB unavailable. Remediation result retained in memory (will not persist across restarts).")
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
                coll = db["remediation_results"]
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