"""Multi-Agent Orchestration service (Milestone 2.3).

Coordinates the Triage Agent and Log Analysis Agent for a submitted bug report:
- runs both agents independently (failure in one does not block the other)
- combines their outputs into a reusable `BugContext`
- persists the context separately in MongoDB (`bug_contexts`) or in-memory fallback

No agent logic is duplicated; existing agent methods are reused.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from pymongo import MongoClient

from backend.services.schemas import (
    AgentRunStatus,
    BugContext,
    DuplicateDetectionRequest,
    DuplicateDetectionResponse,
    LogAnalysisRequest,
    LogAnalysisResponse,
    RemediationRequest,
    RemediationResponse,
    RootCauseRequest,
    RootCauseResponse,
    TriageRequest,
    TriageResponse,
)
from backend.services.triage_agent import TriageAgent
from backend.services.log_analysis_agent import LogAnalysisAgent
from backend.services.duplicate_detection_agent import DuplicateDetectionAgent
from backend.services.root_cause_agent import RootCauseAgent
from backend.services.remediation_agent import RemediationAgent

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")

# Status vocabulary (execution outcome, distinct from analysis completeness):
#   completed            - agent ran and produced a full result
#   partial              - agent ran but analysis is incomplete
#   insufficient_data    - agent ran but had insufficient input
#   failed               - agent raised an exception
#   skipped              - agent was not run (missing required input)


class OrchestrationService:
    """Orchestrates Triage + Log Analysis and persists a combined BugContext."""

    # In-memory fallback storage (class-level, shared across instances).
    _bug_contexts: Dict[str, BugContext] = {}
    _locks_guard = threading.Lock()
    _locks: Dict[str, threading.Lock] = {}

    # ------------------------------------------------------------------
    # Locking / idempotency helpers
    # ------------------------------------------------------------------
    def _get_lock(self, bug_id: str) -> threading.Lock:
        with OrchestrationService._locks_guard:
            if bug_id not in OrchestrationService._locks:
                OrchestrationService._locks[bug_id] = threading.Lock()
            return OrchestrationService._locks[bug_id]

    # ------------------------------------------------------------------
    # Storage helpers
    # ------------------------------------------------------------------
    def _mongo_collection(self):
        mongo_url = os.getenv("MONGODB_URL")
        if not mongo_url:
            return None
        try:
            client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
            db = client["bug_diagnosis_db"]
            return db["bug_contexts"]
        except Exception:
            return None

    def get_context(self, bug_id: str) -> Optional[BugContext]:
        """Retrieve a previously stored BugContext by bug_id."""
        coll = self._mongo_collection()
        if coll is not None:
            try:
                doc = coll.find_one({"bug_id": bug_id}, {"_id": 0})
                if doc is not None:
                    return BugContext(**doc)
            except Exception:
                pass
        return OrchestrationService._bug_contexts.get(bug_id)

    def _store_context(self, bug_id: str, context: BugContext) -> None:
        coll = self._mongo_collection()
        if coll is not None:
            try:
                doc = context.model_dump()
                coll.update_one({"bug_id": bug_id}, {"$set": doc}, upsert=True)
                return
            except Exception:
                pass
        OrchestrationService._bug_contexts[bug_id] = context

    # ------------------------------------------------------------------
    # Overall status derivation
    # ------------------------------------------------------------------
    @staticmethod
    def _overall_status(triage_status: str, log_status: str, dup_status: str = "skipped",
                    rc_status: str = "skipped", rem_status: str = "skipped") -> str:
        """Derive the combined overall status from the three agent statuses.

        Primary agents (triage + log analysis) determine the base status.
        Duplicate detection is supplementary and only upgrades partial→partial
        or completed→completed; it never changes failed/insufficient_data.
        """
        # Base status from the two primary agents (original contract preserved)
        statuses = {triage_status, log_status}
        if statuses == {"failed"}:
            return "failed"
        if triage_status == "failed" or log_status == "failed":
            other = log_status if triage_status == "failed" else triage_status
            if other in ("completed", "partial"):
                return "partial"
            if other == "insufficient_data":
                return "insufficient_data"
            return "failed"
        if triage_status == "completed" and log_status == "completed":
            result = "completed"
        elif triage_status == "insufficient_data" and log_status == "insufficient_data":
            return "insufficient_data"
        elif "partial" in statuses or "insufficient_data" in statuses:
            result = "partial"
        else:
            result = "completed"
        if result == "completed" and any(s not in ("completed", "skipped") for s in (dup_status, rc_status, rem_status)):
            result = "partial"
        return result

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def run_for_bug(self, bug_report: Dict[str, Any], force: bool = False) -> BugContext:
        """Run triage + log analysis for a stored bug report and persist a BugContext.

        Idempotent: returns the existing context unless ``force=True``.
        Failures in one agent do not prevent the other from running.
        """
        bug_id = bug_report["bug_id"]
        lock = self._get_lock(bug_id)
        with lock:
            if not force:
                existing = self.get_context(bug_id)
                if existing is not None:
                    return existing
            return self._execute(bug_report, force=force)

    def _execute(self, bug_report: Dict[str, Any], force: bool = False) -> BugContext:
        bug_id = bug_report["bug_id"]
        title = bug_report.get("title")
        description = bug_report.get("description") or ""
        error_log = bug_report.get("error_log") or ""
        stack_trace = bug_report.get("stack_trace") or ""
        severity = bug_report.get("severity")

        triage_result: Optional[TriageResponse] = None
        log_result: Optional[LogAnalysisResponse] = None
        dup_result: Optional[DuplicateDetectionResponse] = None
        rc_result = None
        rem_result = None
        triage_status = AgentRunStatus(status="skipped")
        log_status = AgentRunStatus(status="skipped")
        dup_status = AgentRunStatus(status="skipped")
        rc_status = AgentRunStatus(status="skipped")
        rem_status = AgentRunStatus(status="skipped")

        # --- Triage Agent (independent) ---------------------------------
        try:
            if title and description:
                triage_req = TriageRequest(
                    bug_id=bug_id,
                    title=title,
                    description=description,
                    error_log=error_log,
                    stack_trace=stack_trace,
                    severity=severity,
                )
                triage_result = TriageAgent().triage(triage_req)
                triage_status = AgentRunStatus(status=triage_result.analysis_status)
            else:
                triage_status = AgentRunStatus(
                    status="skipped", error="Missing title or description"
                )
        except Exception as exc:  # pragma: no cover - defensive
            triage_status = AgentRunStatus(status="failed", error=str(exc)[:300])

        # --- Log Analysis Agent (independent) ---------------------------
        try:
            log_req = LogAnalysisRequest(
                bug_id=bug_id,
                description=description,
                error_log=error_log,
                stack_trace=stack_trace,
            )
            log_result = LogAnalysisAgent().analyze(log_req)
            log_status = AgentRunStatus(status=log_result.analysis_status)
        except Exception as exc:  # pragma: no cover - defensive
            log_status = AgentRunStatus(status="failed", error=str(exc)[:300])

        # --- Duplicate Detection Agent (independent) --------------------
        try:
            dup_req = DuplicateDetectionRequest(
                bug_id=bug_id,
                title=title or "",
                description=description,
                error_log=error_log,
                stack_trace=stack_trace,
                predicted_component=triage_result.affected_component if triage_result is not None else None,
            )
            dup_result = DuplicateDetectionAgent().analyze(dup_req)
            dup_status = AgentRunStatus(status=dup_result.analysis_status)
        except Exception as exc:  # pragma: no cover - defensive
            dup_status = AgentRunStatus(status="failed", error=str(exc)[:300])

        # Store partial context so Root Cause / Remediation agents can reuse upstream results.
        now_partial = datetime.now(timezone.utc).isoformat()
        partial_context = BugContext(
            bug_id=bug_id,
            title=title,
            description=description or None,
            error_log=error_log or None,
            stack_trace=stack_trace or None,
            triage=triage_result,
            log_analysis=log_result,
            duplicate_detection=dup_result,
            triage_status=triage_status,
            log_analysis_status=log_status,
            duplicate_detection_status=dup_status,
            root_cause_status=AgentRunStatus(status="skipped"),
            remediation_status=AgentRunStatus(status="skipped"),
            overall_status="partial",
            created_at=now_partial,
            updated_at=now_partial,
        )
        self._store_context(bug_id, partial_context)

        # --- Root Cause Agent (uses upstream triage/log) -----------------
        try:
            rc_req = RootCauseRequest(
                bug_id=bug_id,
                title=title or "",
                description=description,
                error_log=error_log,
                stack_trace=stack_trace,
            )
            rc_result = RootCauseAgent().analyze(rc_req)
            rc_status = AgentRunStatus(status=rc_result.status if hasattr(rc_result, "status") else "completed")
        except Exception as exc:
            rc_status = AgentRunStatus(status="failed", error=str(exc)[:300])

        # Store partial with root cause.
        partial_context2 = partial_context.model_copy(update={
            "root_cause": rc_result,
            "root_cause_status": rc_status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        self._store_context(bug_id, partial_context2)

        # --- Remediation Agent (uses available upstream results) ---------
        try:
            rem_req = RemediationRequest(
                bug_id=bug_id,
                title=title or "",
                description=description,
                error_log=error_log,
                stack_trace=stack_trace,
            )
            rem_result = RemediationAgent().analyze(rem_req)
            rem_status = AgentRunStatus(status=rem_result.overall_status if hasattr(rem_result, "overall_status") else "completed")
        except Exception as exc:
            rem_status = AgentRunStatus(status="failed", error=str(exc)[:300])

        overall = self._overall_status(
            triage_status.status, log_status.status, dup_status.status,
            rc_status.status, rem_status.status,
        )

        now = datetime.now(timezone.utc).isoformat()
        existing = self.get_context(bug_id) if not force else None
        created_at = existing.created_at if existing is not None else now

        context = BugContext(
            bug_id=bug_id,
            title=title,
            description=description or None,
            error_log=error_log or None,
            stack_trace=stack_trace or None,
            triage=triage_result,
            log_analysis=log_result,
            duplicate_detection=dup_result,
            root_cause=rc_result,
            remediation=rem_result,
            triage_status=triage_status,
            log_analysis_status=log_status,
            duplicate_detection_status=dup_status,
            root_cause_status=rc_status,
            remediation_status=rem_status,
            overall_status=overall,
            created_at=created_at,
            updated_at=now,
        )
        self._store_context(bug_id, context)
        return context