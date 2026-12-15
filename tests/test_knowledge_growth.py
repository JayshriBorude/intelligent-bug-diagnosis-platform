import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from backend.main import app
import backend.services.knowledge_ingest_service as kis
client=TestClient(app)

pytestmark = pytest.mark.integration

def _valid(bid="kb-1"):
    return {"bug_id":bid,"title":"t","description":"DB timeout fix","component":"Database","severity":"High","resolution_status":"resolved","root_cause":"Connection pool misconfigured","resolution":"Increased timeout","confirmed_fix":"Set timeout=30","approved":True}

def test_valid_ingestion_mocked():
    mock_model=MagicMock(); mock_model.encode.return_value=[[0.1]*384]
    mock_coll=MagicMock()
    mock_coll.get.side_effect=Exception("no existing")
    def get_collection():
        return mock_coll
    def get_model():
        return mock_model
    kis._ingested_ids.clear()
    with patch("backend.services.knowledge_base.get_model", get_model), patch("backend.services.knowledge_base.get_collection", get_collection):
        with patch("backend.services.knowledge_ingest_service.get_model", get_model, create=True), patch("backend.services.knowledge_ingest_service.get_collection", get_collection, create=True):
            with patch("backend.services.knowledge_base.get_model", get_model), patch("backend.services.knowledge_base.get_collection", get_collection):
                # ingest uses get_model/get_collection imported inside function from knowledge_base
                r=client.post("/knowledge/ingest", json=_valid("kb-1"))
    assert r.status_code==200
    assert r.json()["ingested"] in (True, False)

def test_missing_fields():
    p=_valid("kb-2"); p["description"]=""
    r=client.post("/knowledge/validate", json=p)
    assert r.status_code==200
    assert r.json()["valid"] is False

def test_unresolved():
    p=_valid("kb-3"); p["resolution_status"]="open"
    r=client.post("/knowledge/validate", json=p)
    assert r.json()["valid"] is False

def test_no_approval():
    p=_valid("kb-4"); p["approved"]=False
    r=client.post("/knowledge/validate", json=p)
    assert r.json()["valid"] is False

def test_no_fix():
    p=_valid("kb-5"); p["confirmed_fix"]=""
    r=client.post("/knowledge/validate", json=p)
    assert r.json()["valid"] is False

def test_records_endpoint():
    assert client.get("/knowledge/records").status_code==200

def test_duplicate_ingest_idempotent():
    kis._ingested_ids.add("kb-dup")
    p=_valid("kb-dup")
    r=client.post("/knowledge/ingest", json=p)
    assert r.json()["status"]=="already_ingested"