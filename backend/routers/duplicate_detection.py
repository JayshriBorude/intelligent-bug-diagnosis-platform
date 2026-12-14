"""Duplicate Detection Agent API routes (Milestone 2.5).

Endpoints:
- POST /duplicate-detection/         - detect duplicate bugs
- GET  /duplicate-detection/{bug_id} - retrieve a stored result
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException

from backend.services.schemas import DuplicateDetectionRequest, DuplicateDetectionResponse
from backend.services.duplicate_detection_agent import DuplicateDetectionAgent

router = APIRouter(prefix="/duplicate-detection", tags=["duplicate-detection"])

_agent = DuplicateDetectionAgent()


@router.post("/", response_model=DuplicateDetectionResponse)
async def detect_duplicates(request: DuplicateDetectionRequest) -> DuplicateDetectionResponse:
    """Find similar historical bug reports and flag potential duplicates."""
    try:
        return _agent.analyze(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Duplicate detection failed: {exc}")


@router.get("/{bug_id}", response_model=Dict[str, Any])
async def get_duplicate_detection_result(bug_id: str) -> Dict[str, Any]:
    """Retrieve a previously stored duplicate detection result by bug_id."""
    result = DuplicateDetectionAgent.get_stored_result(bug_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Duplicate detection result not found for bug_id '{bug_id}'.",
        )
    return result
