from fastapi import APIRouter, HTTPException

from backend.services.remediation_agent import RemediationAgent
from backend.services.schemas import RemediationRequest, RemediationResponse

router = APIRouter(prefix="/remediation", tags=["remediation"])

_agent = RemediationAgent()


@router.post("/", response_model=RemediationResponse)
def analyze_remediation(request: RemediationRequest) -> RemediationResponse:
    return _agent.analyze(request)


@router.get("/{bug_id}", response_model=RemediationResponse)
def get_remediation(bug_id: str) -> RemediationResponse:
    stored = _agent.get_stored_result(bug_id)
    if stored is None:
        raise HTTPException(status_code=404, detail="Remediation result not found")
    return RemediationResponse(**stored)


@router.get("/", response_model=list)
def list_remediation_results():
    local = getattr(RemediationAgent, "_local_results", [])
    return [r.model_dump() if hasattr(r, "model_dump") else r for r in local]
