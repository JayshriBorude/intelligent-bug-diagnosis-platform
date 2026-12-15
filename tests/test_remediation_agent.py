import pytest
import backend.services.remediation_agent as ra
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


@pytest.mark.integration
def test_strong_historical_evidence(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [{"bug_id": "h1", "description": "x", "component": "Auth", "severity": "High", "priority": "P1", "distance": 0.1, "project": "E"}])
    monkeypatch.setattr(ra, "_load_resolutions", lambda: {"h1": "FIXED"})
    resp = client.post("/remediation/", json={"bug_id": "r1", "description": "crash", "top_k": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert data["overall_status"] in ("completed", "partial")
    assert len(data["recommendations"]) >= 1


@pytest.mark.integration
def test_root_cause_hypotheses(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    # inject root cause via monkeypatch OrchestrationService
    class FakeRC:
        root_cause_hypotheses = [type("H", (), {"cause_description": "null input"})()]
    class FakeCtx:
        triage = None
        log_analysis = None
        root_cause = FakeRC()
        duplicate_detection = None
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: FakeCtx())
    resp = client.post("/remediation/", json={"bug_id": "r2", "description": "crash", "top_k": 2})
    assert resp.status_code == 200
    assert any("root cause" in r["title"].lower() or "Address suspected" in r["title"] for r in resp.json()["recommendations"])


@pytest.mark.integration
def test_duplicate_matches(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    class FakeDup:
        candidates = [type("C", (), {"bug_id": "d1"})()]
    class FakeCtx:
        triage = None
        log_analysis = None
        root_cause = None
        duplicate_detection = FakeDup()
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: FakeCtx())
    resp = client.post("/remediation/", json={"bug_id": "r3", "description": "crash", "top_k": 2})
    assert resp.status_code == 200
    assert any("Leverage related" in r["title"] for r in resp.json()["recommendations"])


@pytest.mark.integration
def test_conflicting_evidence(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [{"bug_id": "h1", "description": "x", "component": "DB", "severity": "High", "priority": "P1", "distance": 0.8, "project": "E"}])
    monkeypatch.setattr(ra, "_load_resolutions", lambda: {})
    resp = client.post("/remediation/", json={"bug_id": "r4", "description": "crash", "top_k": 2})
    assert resp.status_code == 200


@pytest.mark.integration
def test_insufficient_evidence(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.post("/remediation/", json={"bug_id": "r5", "description": "", "top_k": 2})
    assert resp.status_code == 200
    assert resp.json()["overall_status"] == "insufficient_evidence"


@pytest.mark.integration
def test_missing_upstream(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.post("/remediation/", json={"bug_id": "r6", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200


@pytest.mark.integration
def test_chromadb_failure(monkeypatch):
    def boom(q, top_k=5):
        raise RuntimeError("down")
    monkeypatch.setattr(ra, "search_similar_bugs", boom)
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.post("/remediation/", json={"bug_id": "r7", "description": "crash", "top_k": 2})
    assert resp.status_code == 200


@pytest.mark.safe
def test_missing_csv(monkeypatch, tmp_path):
    monkeypatch.setattr(ra, "CSV_PATH", tmp_path / "nope.csv")
    ra._resolution_cache = None
    assert ra._load_resolutions() == {}


@pytest.mark.integration
def test_confidence_boundaries(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [{"bug_id": "h1", "description": "x", "component": "Auth", "severity": "High", "priority": "P1", "distance": 0.1, "project": "E"}])
    monkeypatch.setattr(ra, "_load_resolutions", lambda: {})
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.post("/remediation/", json={"bug_id": "r9", "description": "crash", "top_k": 2})
    for r in resp.json()["recommendations"]:
        assert 0.0 <= r["confidence_score"] <= 1.0


@pytest.mark.integration
def test_structured_response(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.post("/remediation/", json={"bug_id": "r10", "description": "crash", "top_k": 2})
    data = resp.json()
    assert "recommendations" in data
    assert "overall_status" in data
    assert "storage_status" in data


@pytest.mark.integration
def test_backward_compat(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [])
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: None)
    resp = client.get("/remediation/")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.integration
def test_exception_handling(monkeypatch):
    monkeypatch.setattr(ra, "search_similar_bugs", lambda q, top_k=5: [{"bug_id": "h1", "description": "x", "component": "Auth", "severity": "High", "priority": "P1", "distance": 0.1, "project": "E"}])
    class FakeLA:
        exception_type = "NullPointerException"
        error_message = "null"
    class FakeCtx:
        triage = None
        log_analysis = FakeLA()
        root_cause = None
        duplicate_detection = None
    monkeypatch.setattr("backend.services.orchestration_service.OrchestrationService.get_context", lambda self, bid: FakeCtx())
    resp = client.post("/remediation/", json={"bug_id": "r11", "description": "crash", "top_k": 2})
    assert resp.status_code == 200
    assert any("Handle" in r["title"] for r in resp.json()["recommendations"])
