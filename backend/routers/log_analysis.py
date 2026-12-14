"""Log Analysis Agent API routes (Milestone 2.2).

Endpoints:
- POST /log-analysis/         - analyze an error log / stack trace
- GET  /log-analysis/{bug_id} - retrieve a previously stored log analysis result
- GET  /log-analysis/         - list recent log analysis results (in-memory fallback)

Existing endpoints (POST /bugs, GET /bugs, triage routes, etc.) are untouched.
"""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from backend.services.schemas import LogAnalysisRequest, LogAnalysisResponse
from backend.services.log_analysis_agent import LogAnalysisAgent

router = APIRouter(prefix="/log-analysis", tags=["log-analysis"])

_agent = LogAnalysisAgent()


@router.post("/", response_model=LogAnalysisResponse)
async def analyze_log(request: LogAnalysisRequest) -> LogAnalysisResponse:
    """Analyze an error log / stack trace and return structured findings."""
    try:
        return _agent.analyze(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # pragma: no cover - defensive
        raise HTTPException(status_code=500, detail=f"Log analysis failed: {exc}")


@router.get("/{bug_id}", response_model=Dict[str, Any])
async def get_log_analysis_result(bug_id: str) -> Dict[str, Any]:
    """Retrieve a previously stored log analysis result by bug_id."""
    result = LogAnalysisAgent.get_stored_result(bug_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Log analysis result not found for bug_id '{bug_id}'.",
        )
    return result


@router.get("/", response_model=List[Dict[str, Any]])
async def list_log_analysis_results(limit: int = 10) -> List[Dict[str, Any]]:
    """List recent log analysis results (most recent first)."""
    local = getattr(LogAnalysisAgent, "_local_results", [])
    items = [it.model_dump() if hasattr(it, "model_dump") else it for it in local]
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return items[:limit]