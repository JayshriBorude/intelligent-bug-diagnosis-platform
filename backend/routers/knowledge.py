from fastapi import APIRouter
from backend.services.schemas import KnowledgeIngestRequest, KnowledgeValidationResponse, KnowledgeIngestResponse
from backend.services.knowledge_ingest_service import validate, ingest, list_records

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

@router.post("/validate", response_model=KnowledgeValidationResponse)
def validate_endpoint(req: KnowledgeIngestRequest):
    return validate(req)

@router.post("/ingest", response_model=KnowledgeIngestResponse)
def ingest_endpoint(req: KnowledgeIngestRequest):
    return ingest(req)

@router.get("/records")
def records(limit: int = 50):
    return list_records(limit=limit)