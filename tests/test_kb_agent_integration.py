"""Focused tests for M4.2 Knowledge Base agent integration (mocked)."""

import os
import pytest
from unittest.mock import MagicMock, patch

from backend.services.schemas import (
    DuplicateDetectionRequest,
    RemediationRequest,
    RootCauseRequest,
)
from backend.services.knowledge_base import search_similar_bugs

pytestmark = pytest.mark.safe


def _mock_collection_with_ingested():
    """Mock collection that returns an ingested record with root_cause/resolution."""
    coll = MagicMock()
    coll.query.return_value = {
        "ids": [["kb-test-1"]],
        "metadatas": [[{
            "bug_id": "kb-test-1",
            "source_project": "m42_curated",
            "component": "Database",
            "severity": "High",
            "priority": "P2",
            "root_cause": "Connection pool misconfigured",
            "resolution": "Increased timeout to 30s",
            "resolution_status": "resolved",
            "source": "m42_curated",
        }]],
        "documents": [["DB timeout fix description"]],
        "distances": [[0.1]],
    }
    coll.get.return_value = {"ids": [], "metadatas": [], "documents": []}
    return coll


def _mock_collection_historical_only():
    """Mock collection that returns a historical record without root_cause/resolution."""
    coll = MagicMock()
    coll.query.return_value = {
        "ids": [["Mozilla_123"]],
        "metadatas": [[{
            "bug_id": "123",
            "source_project": "Mozilla",
            "component": "Database",
            "severity": "High",
            "priority": "P2",
        }]],
        "documents": [["Historical DB timeout"]],
        "distances": [[0.5]],
    }
    coll.get.return_value = {"ids": [], "metadatas": [], "documents": []}
    return coll


def test_search_returns_new_metadata():
    coll = _mock_collection_with_ingested()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll):
        results = search_similar_bugs("DB timeout", top_k=5)
    assert len(results) == 1
    assert results[0]["root_cause"] == "Connection pool misconfigured"
    assert results[0]["resolution"] == "Increased timeout to 30s"
    assert results[0]["resolution_status"] == "resolved"
    assert results[0]["source"] == "m42_curated"
    assert results[0]["source_project"] == "m42_curated"


def test_search_historical_no_new_metadata():
    coll = _mock_collection_historical_only()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll):
        results = search_similar_bugs("DB timeout", top_k=5)
    assert len(results) == 1
    assert results[0]["root_cause"] is None
    assert results[0]["resolution"] is None
    assert results[0]["resolution_status"] is None
    assert results[0]["source"] is None
    # Existing fields preserved
    assert results[0]["bug_id"] == "123"
    assert results[0]["component"] == "Database"


def test_root_cause_uses_ingested_root_cause():
    from backend.services.root_cause_agent import RootCauseAgent
    coll = _mock_collection_with_ingested()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = RootCauseAgent()
    req = RootCauseRequest(bug_id="test-rc", description="DB timeout", error_log="timeout")
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll), \
         patch("backend.services.root_cause_agent._load_resolutions", return_value={}):
        res = agent.analyze(req)
    # Supporting evidence should include historical_root_cause
    assert len(res.supporting_evidence) == 1
    assert res.supporting_evidence[0].historical_root_cause == "Connection pool misconfigured"
    assert res.supporting_evidence[0].historical_resolution_text == "Increased timeout to 30s"
    # Should have a hypothesis from ingested root cause
    rc_hyps = [h for h in res.root_cause_hypotheses if "Ingested knowledge base indicates" in h.cause_description]
    assert len(rc_hyps) >= 1


def test_root_cause_uses_ingested_resolution():
    from backend.services.root_cause_agent import RootCauseAgent
    coll = _mock_collection_with_ingested()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = RootCauseAgent()
    req = RootCauseRequest(bug_id="test-rc2", description="DB timeout", error_log="timeout")
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll), \
         patch("backend.services.root_cause_agent._load_resolutions", return_value={}):
        res = agent.analyze(req)
    res_hyps = [h for h in res.root_cause_hypotheses if "Ingested knowledge base resolution" in h.cause_description]
    assert len(res_hyps) >= 1


def test_remediation_uses_ingested_resolution():
    from backend.services.remediation_agent import RemediationAgent
    coll = _mock_collection_with_ingested()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = RemediationAgent()
    req = RemediationRequest(bug_id="test-rem", description="DB timeout", error_log="timeout")
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll), \
         patch("backend.services.remediation_agent._load_resolutions", return_value={}):
        res = agent.analyze(req)
    r1b = [r for r in res.recommendations if r.recommendation_id == "R1b"]
    assert len(r1b) >= 1
    assert "Increased timeout to 30s" in r1b[0].supporting_evidence[0]


def test_remediation_fallback_no_resolution():
    from backend.services.remediation_agent import RemediationAgent
    coll = _mock_collection_historical_only()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = RemediationAgent()
    req = RemediationRequest(bug_id="test-rem2", description="DB timeout", error_log="timeout")
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll), \
         patch("backend.services.remediation_agent._load_resolutions", return_value={}):
        res = agent.analyze(req)
    r1b = [r for r in res.recommendations if r.recommendation_id == "R1b"]
    assert len(r1b) == 0  # no ingested resolution -> no R1b


def test_duplicate_detection_unchanged():
    from backend.services.duplicate_detection_agent import DuplicateDetectionAgent
    coll = _mock_collection_with_ingested()
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = DuplicateDetectionAgent()
    req = DuplicateDetectionRequest(bug_id="test-dup", description="DB timeout", similarity_threshold=0.85)
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll):
        res = agent.analyze(req)
    assert len(res.candidates) == 1
    assert res.candidates[0].bug_id == "kb-test-1"
    assert res.candidates[0].similarity_score == 0.95  # 1 - 0.1/2


def test_no_retrieval_safe():
    from backend.services.root_cause_agent import RootCauseAgent
    coll = MagicMock()
    coll.query.return_value = {"ids": [[]], "metadatas": [[]], "documents": [[]], "distances": [[]]}
    coll.get.return_value = {"ids": [], "metadatas": [], "documents": []}
    model = MagicMock()
    model.encode.return_value = __import__('numpy').array([[0.1] * 384])
    agent = RootCauseAgent()
    req = RootCauseRequest(bug_id="test-empty", description="DB timeout", error_log="timeout")
    with patch("backend.services.knowledge_base.get_model", return_value=model), \
         patch("backend.services.knowledge_base.get_collection", return_value=coll), \
         patch("backend.services.root_cause_agent._load_resolutions", return_value={}):
        res = agent.analyze(req)
    assert res.status == "insufficient_data"
    assert res.root_cause_hypotheses == []
    assert res.confidence_score == 0.0
