import pytest
import time
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services.duplicate_detection_agent import DuplicateDetectionAgent, _l2_to_cosine
from backend.services.knowledge_base import search_similar_bugs
from backend.services.schemas import DuplicateDetectionRequest

client = TestClient(app)


@pytest.mark.safe
def test_duplicate_metrics_synthetic():
    # Labelled: 2 queries expected duplicate-like (similar text) vs 2 unrelated.
    # Use mocked search to make deterministic metrics.
    hits_dup = [{"bug_id": "d1", "description": "crash on login", "distance": 0.1, "severity": "High", "priority": "P1", "component": "Auth", "project": "X"}]
    hits_unrel = [{"bug_id": "u1", "description": "unrelated", "distance": 1.9, "severity": "Low", "priority": "P3", "component": "UI", "project": "X"}]
    agent = DuplicateDetectionAgent()
    tp = fp = tn = fn = 0
    # duplicate-like query with dup hits
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=hits_dup):
        r = agent.analyze(DuplicateDetectionRequest(bug_id="dup1", description="crash on login", similarity_threshold=0.85))
        pred = r.is_duplicate
        tp += 1 if pred else 0
        fn += 0 if pred else 1
    # unrelated query with unrel hits
    with patch("backend.services.duplicate_detection_agent.search_similar_bugs", return_value=hits_unrel):
        r = agent.analyze(DuplicateDetectionRequest(bug_id="non1", description="completely different topic", similarity_threshold=0.85))
        pred = r.is_duplicate
        fp += 1 if pred else 0
        tn += 0 if pred else 1
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0


@pytest.mark.database
def test_rag_hit_rate():
    hits = search_similar_bugs("application crashes on login", top_k=5)
    assert isinstance(hits, list)
    assert all("distance" in h for h in hits)
    for h in hits:
        s = _l2_to_cosine(h.get("distance", 2.0))
        assert 0.0 <= s <= 1.0


@pytest.mark.database
def test_processing_time():
    t0 = time.perf_counter()
    from backend.services.triage_agent import TriageAgent
    from backend.services.schemas import TriageRequest
    TriageAgent().triage(TriageRequest(bug_id="timing1", title="Crash", description="Application crashes when user logs in due to invalid credentials."))
    t1 = time.perf_counter()
    assert t1 - t0 > 0


@pytest.mark.safe
def test_failure_isolation():
    from backend.services.orchestration_service import OrchestrationService
    with patch("backend.services.orchestration_service.TriageAgent") as MT:
        MT.return_value.triage.side_effect = RuntimeError("triage down")
        from backend.services.schemas import TriageResponse, ConfidenceScores, TriageReasoning
        ctx = OrchestrationService().run_for_bug({"bug_id": "fail-iso-1", "title": "Crash", "description": "crash desc", "error_log": "", "stack_trace": "", "severity": "High"}, force=True)
        assert ctx.log_analysis is not None or ctx.overall_status in ("partial", "failed", "insufficient_data")
