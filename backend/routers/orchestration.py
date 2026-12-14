"""Multi-Agent Orchestration API routes (Milestone 2.3).

Endpoints:
- POST /orchestrate/{bug_id}   - (re)run orchestration for an existing bug
- GET  /bug-context/{bug_id}   - retrieve the combined bug context
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query

from backend.services.orchestration_service import OrchestrationService

router = APIRouter(tags=["orchestration"])

_service = OrchestrationService()


def _load_bug_report(bug_id: str) -> Optional[Dict[str, Any]]:
    """Best-effort lookup of an original bug report by bug_id."""
    # MongoDB
    try:
        from pymongo import MongoClient
        import os

        mongo_url = os.getenv("MONGODB_URL")
        if mongo_url:
            client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
            db = client["bug_diagnosis_db"]
            coll = db["bug_reports"]
            doc = coll.find_one({"bug_id": bug_id}, {"_id": 0})
            if doc is not None:
                return doc
    except Exception:
        pass

    # In-memory fallback (backend.main)
    try:
        import backend.main as main_mod

        for report in getattr(main_mod, "local_bug_reports", []):
            if report.get("bug_id") == bug_id:
                return report
    except Exception:
        pass

    # Fall back to an existing BugContext's stored fields
    ctx = _service.get_context(bug_id)
    if ctx is not None:
        data = ctx.model_dump() if hasattr(ctx, "model_dump") else ctx
        return {
            "bug_id": data.get("bug_id"),
            "title": data.get("title"),
            "description": data.get("description") or "",
            "error_log": data.get("error_log") or "",
            "stack_trace": data.get("stack_trace") or "",
            "severity": None,
        }
    return None


@router.post("/orchestrate/{bug_id}")
async def orchestrate_bug(
    bug_id: str, force: bool = Query(default=False)
) -> Dict[str, Any]:
    """(Re)run the orchestration pipeline for an existing bug."""
    report = _load_bug_report(bug_id)
    if report is None:
        raise HTTPException(
            status_code=404,
            detail=f"Bug report not found for bug_id '{bug_id}'.",
        )
    try:
        context = _service.run_for_bug(report, force=force)
    except Exception as exc:  # pragma: no cover - defensive
        raise HTTPException(status_code=500, detail=f"Orchestration failed: {exc}")
    return context.model_dump() if hasattr(context, "model_dump") else context


@router.get("/bug-context/{bug_id}")
async def get_bug_context(bug_id: str) -> Dict[str, Any]:
    """Retrieve the combined bug context produced by orchestration."""
    context = _service.get_context(bug_id)
    if context is None:
        raise HTTPException(
            status_code=404,
            detail=f"Bug context not found for bug_id '{bug_id}'.",
        )
    return context.model_dump() if hasattr(context, "model_dump") else context