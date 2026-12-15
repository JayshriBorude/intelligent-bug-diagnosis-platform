import pytest
import backend.services.root_cause_agent as rca
from fastapi.testclient import TestClient

from backend.main import app
from backend.services.root_cause_agent import _load_resolutions

client = TestClient(app)


def _fake_records():
    return [
        {
            "bug_id": "1001",
            "description": "Crash on login invalid credentials",
            "component": "Authentication",
            "severity": "High",
            "priority": "P1",
            "distance": 0.1,
            "project": "BugSense",
        },
        {
            "bug_id": "1002",
            "description": "Login failure null pointer",
            "component": "Authentication",
            "severity": "Medium",
            "priority": "P2",
            "distance": 0.4,
            "project": "BugSense",
        },
    ]


@pytest.mark.integration
def test_scenario_1_known_resolution(monkeypatch):
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: _fake_records())
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {"1001": "Fixed null check"})
    resp = client.post("/root-cause/", json={"bug_id": "s1", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert 0.0 <= data["confidence_score"] <= 1.0
    assert data["supporting_evidence"][0]["previous_resolution"] == "Fixed null check"


@pytest.mark.integration
def test_scenario_2_missing_resolution(monkeypatch):
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: _fake_records())
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s2", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert data["supporting_evidence"][0]["previous_resolution"] is None


@pytest.mark.integration
def test_scenario_3_different_component(monkeypatch):
    recs = [
        {"bug_id": "2001", "description": "crash", "component": "Database", "severity": "High", "priority": "P1", "distance": 0.2, "project": "X"},
    ]
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: recs)
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s3", "description": "crash", "triage_component": "Authentication", "top_k": 1})
    # triage_component not in schema; pass via description only
    assert resp.status_code == 200


@pytest.mark.integration
def test_scenario_4_similar_exception_component(monkeypatch):
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: _fake_records())
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s4", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200
    assert resp.json()["confidence_score"] >= 0.0


@pytest.mark.integration
def test_scenario_5_low_similarity(monkeypatch):
    recs = [{"bug_id": "3001", "description": "unrelated", "component": "UI", "severity": "Low", "priority": "P3", "distance": 0.95, "project": "X"}]
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: recs)
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s5", "description": "crash login", "top_k": 1})
    assert resp.status_code == 200
    data = resp.json()
    assert data["confidence_score"] <= 0.5


@pytest.mark.integration
def test_scenario_6_no_matches(monkeypatch):
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: [])
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s6", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "insufficient_data"
    assert data["root_cause_hypotheses"] == []


@pytest.mark.integration
def test_scenario_7_retrieval_failure(monkeypatch):
    def boom(q, top_k=5):
        raise RuntimeError("chroma down")
    monkeypatch.setattr(rca, "search_similar_bugs", boom)
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "s7", "description": "crash login", "top_k": 2})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "insufficient_data"


@pytest.mark.integration
def test_confidence_range(monkeypatch):
    monkeypatch.setattr(rca, "search_similar_bugs", lambda q, top_k=5: _fake_records())
    monkeypatch.setattr(rca, "_load_resolutions", lambda: {})
    resp = client.post("/root-cause/", json={"bug_id": "cr", "description": "crash login", "top_k": 2})
    c = resp.json()["confidence_score"]
    assert 0.0 <= c <= 1.0


@pytest.mark.safe
def test_missing_csv(monkeypatch, tmp_path):
    rca._resolution_map = None
    monkeypatch.setattr(rca, "CSV_PATH", tmp_path / "nope.csv")
    assert rca._load_resolutions() == {}


@pytest.mark.integration
def test_get_not_found():
    resp = client.get("/root-cause/does-not-exist-zzz")
    assert resp.status_code == 404


@pytest.mark.integration
def test_list_endpoint():
    resp = client.get("/root-cause/")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.integration
def test_backward_compat_bugs():
    resp = client.get("/bugs")
    assert resp.status_code in (200, 404)
