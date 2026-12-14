"""Triage Agent API routes (Milestone 2.1).

Endpoints:
- POST /triage         - classify a bug report (severity, priority, component)
- GET  /triage/{bug_id} - retrieve a previously stored triage result
- GET  /triage         - list recent triage results (in-memory fallback)

Existing endpoints (POST /bugs, GET /bugs, etc.) are untouched.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException

from backend.services.schemas import TriageRequest, TriageResponse
from backend.services.triage_agent import TriageAgent

router = APIRouter(prefix="/triage", tags=["triage"])

_agent = TriageAgent()


@router.post("/", response_model=TriageResponse)
async def triage_bug(request: TriageRequest) -> TriageResponse:
    """Analyze a bug report and return triage predictions."""
    try:
        result = _agent.triage(request)
        _agent.store_result(result)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # pragma: no cover - defensive
        raise HTTPException(status_code=500, detail=f"Triage failed: {exc}")


@router.get("/{bug_id}", response_model=Dict[str, Any])
async def get_triage_result(bug_id: str) -> Dict[str, Any]:
    """Retrieve a previously stored triage result by bug_id."""
    result = TriageAgent.get_stored_result(bug_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Triage result not found for bug_id '{bug_id}'.")
    return result


@router.get("/", response_model=List[Dict[str, Any]])
async def list_triage_results(limit: int = 10) -> List[Dict[str, Any]]:
    """List recent triage results (most recent first)."""
    local = getattr(TriageAgent, "_local_results", [])
    items = [it.model_dump() if hasattr(it, "model_dump") else it for it in local]
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return items[:limit]
