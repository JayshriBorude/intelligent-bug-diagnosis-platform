from fastapi import APIRouter, HTTPException

from backend.services.root_cause_agent import RootCauseAgent
from backend.services.schemas import RootCauseRequest, RootCauseResponse

router = APIRouter(prefix="/root-cause", tags=["root-cause"])

_agent = RootCauseAgent()


@router.post("/", response_model=RootCauseResponse)
def analyze_root_cause(request: RootCauseRequest) -> RootCauseResponse:
    return _agent.analyze(request)


@router.get("/{bug_id}", response_model=RootCauseResponse)
def get_root_cause(bug_id: str) -> RootCauseResponse:
    stored = _agent.get_stored_result(bug_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Root cause result not found")
    return RootCauseResponse(**stored)


@router.get("/", response_model=list)
def list_root_cause_results():
    local = getattr(RootCauseAgent, "_local_results", [])
    return [r.model_dump() if hasattr(r, "model_dump") else r for r in local]
