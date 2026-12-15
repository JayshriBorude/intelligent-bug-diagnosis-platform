"""Unit and integration tests for the Duplicate Detection Agent (Milestone 2.5).

Covers:
- Empty input returns insufficient_data
- Non-empty input with mocked ChromaDB returns candidates
- Similarity threshold filtering (is_duplicate flag)
- L2-to-cosine conversion
- Storage fallback (in-memory)
- API endpoint POST /duplicate-detection/
- API endpoint GET /duplicate-detection/{bug_id}
- API 404 for unknown bug_id
- Orchestration pipeline includes duplicate_detection field
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.services.schemas import DuplicateDetectionRequest, DuplicateDetectionResponse
from backend.services.duplicate_detection_agent import DuplicateDetectionAgent, _l2_to_cosine
from backend.services.orchestration_service import OrchestrationService
from backend.main import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clear_state():
    if hasattr(DuplicateDetectionAgent, "_local_results"):
        DuplicateDetectionAgent._local_results.clear()
    with patch.object(OrchestrationService, "_mongo_collection", return_value=None):
        OrchestrationService._bug_contexts.clear()
        OrchestrationService._locks.clear()
        yield
        OrchestrationService._bug_contexts.clear()
    if hasattr(DuplicateDetectionAgent, "_local_results"):
        DuplicateDetectionAgent._local_results.clear()


_MOCK_HITS = [
    {"bug_id": "h1", "description": "NullPointerException in login", "distance": 0.1,
     "severity": "High", "priority": "P2", "component": "Auth", "project": "Eclipse"},
    {"bug_id": "h2", "description": "Login crash on null user", "distance": 0.5,
     "severity": "Medium", "priority": "P3", "component": "Auth", "project": "Mozilla"},
]


# ---------------------------------------------------------------------------
# Unit tests — agent
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_empty_input_returns_insufficient_data():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="e1", title="", description="", error_log="", stack_trace="")
    resp = agent.analyze(req)
    assert resp.analysis_status == "insufficient_data"
    assert resp.is_duplicate is False
    assert resp.candidates == []


@pytest.mark.safe
def test_non_empty_input_returns_candidates():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="t1", description="NullPointerException in login handler")
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        resp = agent.analyze(req)
    assert resp.analysis_status == "completed"
    assert len(resp.candidates) == 2
    assert resp.candidates[0].bug_id == "h1"


@pytest.mark.safe
def test_similarity_threshold_flags_duplicates():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(
        bug_id="t2", description="crash on login",
        similarity_threshold=0.90,
    )
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        resp = agent.analyze(req)
    # distance=0.1 -> score=1-0.1/2=0.95 (above 0.90), distance=0.5 -> score=1-0.5/2=0.75 (below 0.90)
    assert resp.candidates[0].is_duplicate is True
    assert resp.candidates[1].is_duplicate is False
    assert resp.is_duplicate is True
    assert resp.duplicate_count == 1


@pytest.mark.safe
def test_no_duplicates_when_threshold_high():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(
        bug_id="t3", description="crash on login",
        similarity_threshold=0.999,
    )
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        resp = agent.analyze(req)
    assert resp.is_duplicate is False
    assert resp.duplicate_count == 0


@pytest.mark.safe
def test_l2_to_cosine_conversion():
    # ChromaDB returns squared L2 distance for normalized embeddings.
    # Formula: cosine = 1 - distance / 2  (empirically verified, sq_err=0)
    assert _l2_to_cosine(0.0) == pytest.approx(1.0)   # identical vectors
    assert _l2_to_cosine(2.0) == pytest.approx(0.0)   # opposite vectors
    assert _l2_to_cosine(1.0) == pytest.approx(0.5)   # orthogonal vectors
    # distance=0.04 -> 1 - 0.04/2 = 0.98
    assert _l2_to_cosine(0.04) == pytest.approx(0.98)
    # distance=0.25 -> 1 - 0.25/2 = 0.875
    assert _l2_to_cosine(0.25) == pytest.approx(0.875)
    # Clamped to [0, 1]
    assert _l2_to_cosine(3.0) == 0.0


@pytest.mark.safe
def test_candidates_sorted_by_score_descending():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="t4", description="crash")
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        resp = agent.analyze(req)
    scores = [c.similarity_score for c in resp.candidates]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.safe
def test_chromadb_failure_returns_empty_candidates():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="t5", description="crash on login")
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", side_effect=RuntimeError("db down")):
        resp = agent.analyze(req)
    assert resp.analysis_status == "completed"
    assert resp.candidates == []
    assert resp.is_duplicate is False


@pytest.mark.safe
def test_store_and_retrieve_in_memory():
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="store1", description="crash")
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS), \
         patch.dict("os.environ", {"MONGODB_URL": ""}):
        resp = agent.analyze(req)
    assert resp.storage_status == "retained_in_memory"
    retrieved = DuplicateDetectionAgent.get_stored_result("store1")
    assert retrieved is not None
    assert retrieved["bug_id"] == "store1"


@pytest.mark.safe
def test_get_stored_result_unknown_returns_none():
    assert DuplicateDetectionAgent.get_stored_result("does-not-exist") is None


# ---------------------------------------------------------------------------
# API integration tests
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_api_post_duplicate_detection():
    client = TestClient(app)
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        r = client.post("/duplicate-detection/", json={
            "bug_id": "api1",
            "description": "NullPointerException in login handler",
            "similarity_threshold": 0.85,
        })
    assert r.status_code == 200
    data = r.json()
    assert data["bug_id"] == "api1"
    assert "candidates" in data
    assert "is_duplicate" in data
    assert "analysis_status" in data


@pytest.mark.integration
def test_api_post_empty_input_returns_insufficient_data():
    client = TestClient(app)
    r = client.post("/duplicate-detection/", json={"bug_id": "api2"})
    assert r.status_code == 200
    assert r.json()["analysis_status"] == "insufficient_data"


@pytest.mark.integration
def test_api_get_stored_result():
    client = TestClient(app)
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        client.post("/duplicate-detection/", json={"bug_id": "api3", "description": "crash"})
    r = client.get("/duplicate-detection/api3")
    assert r.status_code == 200
    assert r.json()["bug_id"] == "api3"


@pytest.mark.integration
def test_api_get_unknown_returns_404():
    client = TestClient(app)
    r = client.get("/duplicate-detection/does-not-exist-xyz")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Orchestration integration
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_orchestration_includes_duplicate_detection():
    report = {
        "bug_id": "orch1",
        "title": "Crash on login",
        "description": "Application crashes when user logs in.",
        "error_log": "ValueError: bad input",
        "stack_trace": 'File "a.py", line 3, in f\nValueError: bad input',
        "severity": "High",
    }
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML, \
         patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=_MOCK_HITS):
        from backend.services.schemas import ConfidenceScores, LogAnalysisConfidence, TriageReasoning, TriageResponse, LogAnalysisResponse
        MT.return_value.triage.return_value = TriageResponse(
            bug_id="orch1", predicted_severity="High", predicted_priority="P2",
            affected_component="Core",
            confidence_scores=ConfidenceScores(severity=0.9, priority=0.8, component=0.7),
            reasoning=TriageReasoning(severity="r", priority="r", component="r"),
            analysis_status="completed",
        )
        ML.return_value.analyze.return_value = LogAnalysisResponse(
            bug_id="orch1", log_format_detected="python_traceback",
            confidence=LogAnalysisConfidence(overall=0.9, exception_detection=1.0,
                error_message=1.0, failure_point=1.0, code_path=1.0, format_detection=1.0),
            analysis_reasoning="r", analysis_status="completed",
            storage_status="retained_in_memory",
        )
        ctx = OrchestrationService().run_for_bug(report)

    assert ctx.duplicate_detection is not None
    assert ctx.duplicate_detection_status.status in ("completed", "insufficient_data", "failed")
    # Overall now accounts for all five agents; Root Cause/Remediation are
    # unmocked here so overall is expected to be partial or completed.
    assert ctx.overall_status in ("completed", "partial")
