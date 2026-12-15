"""Unit tests for the Milestone 2.3 Multi-Agent Orchestration.

Covers:
- Normal submission with description + stack trace
- Description-only submission
- Logs-only submission
- Submission without logs
- Triage Agent failure
- Log Analysis Agent failure
- Both agents failing
- Multiple independent bug submissions
- Combined context retrieval
- Missing bug-context retrieval (404)
- Idempotency and forced reprocessing
- Existing /bugs, /triage/, /log-analysis/ compatibility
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

from backend.services.schemas import (
    AgentRunStatus,
    BugContext,
    ConfidenceScores,
    LogAnalysisConfidence,
    LogAnalysisResponse,
    TriageReasoning,
    TriageResponse,
)
from backend.services.orchestration_service import OrchestrationService
from backend.main import app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _clear_state():
    # Patch _mongo_collection to return None for all unit tests so they use
    # the in-memory dict exclusively, regardless of live MongoDB state.
    # This prevents stale MongoDB documents from causing idempotency failures.
    with patch.object(OrchestrationService, "_mongo_collection", return_value=None):
        OrchestrationService._bug_contexts.clear()
        OrchestrationService._locks.clear()
        try:
            import backend.main as main_mod

            main_mod.local_bug_reports.clear()
            # clear triage/log in-memory results too
            if hasattr(main_mod, "TriageAgent"):
                pass
        except Exception:
            pass
        try:
            from backend.services.triage_agent import TriageAgent

            if hasattr(TriageAgent, "_local_results"):
                TriageAgent._local_results.clear()
        except Exception:
            pass
        try:
            from backend.services.log_analysis_agent import LogAnalysisAgent

            if hasattr(LogAnalysisAgent, "_local_results"):
                LogAnalysisAgent._local_results.clear()
        except Exception:
            pass
        yield
        OrchestrationService._bug_contexts.clear()


def _triage_resp(bug_id="b1", status="completed"):
    return TriageResponse(
        bug_id=bug_id,
        predicted_severity="High",
        predicted_priority="P2",
        affected_component="Core",
        confidence_scores=ConfidenceScores(severity=0.9, priority=0.8, component=0.7),
        reasoning=TriageReasoning(severity="r", priority="r", component="r"),
        analysis_status=status,
    )


def _log_resp(bug_id="b1", status="completed"):
    return LogAnalysisResponse(
        bug_id=bug_id,
        log_format_detected="python_traceback",
        confidence=LogAnalysisConfidence(
            overall=0.9,
            exception_detection=1.0,
            error_message=1.0,
            failure_point=1.0,
            code_path=1.0,
            format_detection=1.0,
        ),
        analysis_reasoning="reasoning",
        analysis_status=status,
        storage_status="retained_in_memory",
    )


BUG_REPORT_FULL = {
    "bug_id": "b1",
    "title": "Crash on login",
    "description": "Application crashes when user logs in.",
    "error_log": "ValueError: bad input",
    "stack_trace": 'File "a.py", line 3, in f\nValueError: bad input',
    "severity": "High",
}


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_normal_submission_with_stack_trace():
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b1", "completed")
        ML.return_value.analyze.return_value = _log_resp("b1", "completed")
        ctx = OrchestrationService().run_for_bug(BUG_REPORT_FULL)
    # Overall now accounts for all five agents; unmocked supplementary agents
    # may produce partial/insufficient, so overall is at most partial.
    assert ctx.overall_status in ("completed", "partial", "insufficient_data")
    assert ctx.triage_status.status == "completed"
    assert ctx.log_analysis_status.status == "completed"
    assert ctx.triage is not None
    assert ctx.log_analysis is not None


@pytest.mark.safe
def test_description_only_submission():
    report = {"bug_id": "b2", "title": "Bug", "description": "Something broke.", "error_log": "", "stack_trace": "", "severity": "Medium"}
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b2", "completed")
        ML.return_value.analyze.return_value = _log_resp("b2", "insufficient_data")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.triage_status.status == "completed"
    assert ctx.log_analysis_status.status == "insufficient_data"
    assert ctx.overall_status == "partial"


@pytest.mark.safe
def test_logs_only_submission():
    report = {"bug_id": "b3", "title": "", "description": "x", "error_log": "ERROR boom", "stack_trace": "", "severity": "Medium"}
    # title empty -> triage skipped
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        ML.return_value.analyze.return_value = _log_resp("b3", "partial")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.triage_status.status == "skipped"
    assert ctx.log_analysis_status.status == "partial"
    assert ctx.overall_status == "partial"
    MT.return_value.triage.assert_not_called()


@pytest.mark.safe
def test_submission_without_logs():
    report = {"bug_id": "b4", "title": "Bug", "description": "desc", "error_log": "", "stack_trace": "", "severity": "Low"}
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b4", "completed")
        ML.return_value.analyze.return_value = _log_resp("b4", "insufficient_data")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.overall_status == "partial"
    assert ctx.log_analysis_status.status == "insufficient_data"


@pytest.mark.safe
def test_triage_failure():
    report = dict(BUG_REPORT_FULL, bug_id="b5")
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.side_effect = RuntimeError("triage boom")
        ML.return_value.analyze.return_value = _log_resp("b5", "completed")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.triage_status.status == "failed"
    assert "triage boom" in (ctx.triage_status.error or "")
    assert ctx.log_analysis_status.status == "completed"
    assert ctx.overall_status == "partial"
    assert ctx.triage is None


@pytest.mark.safe
def test_log_analysis_failure():
    report = dict(BUG_REPORT_FULL, bug_id="b6")
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b6", "completed")
        ML.return_value.analyze.side_effect = RuntimeError("log boom")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.log_analysis_status.status == "failed"
    assert "log boom" in (ctx.log_analysis_status.error or "")
    assert ctx.triage_status.status == "completed"
    assert ctx.overall_status == "partial"
    assert ctx.log_analysis is None


@pytest.mark.safe
def test_both_agents_failing():
    report = dict(BUG_REPORT_FULL, bug_id="b7")
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.side_effect = RuntimeError("t boom")
        ML.return_value.analyze.side_effect = RuntimeError("l boom")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.triage_status.status == "failed"
    assert ctx.log_analysis_status.status == "failed"
    assert ctx.overall_status == "failed"


@pytest.mark.safe
def test_multiple_independent_submissions():
    for i in range(3):
        bid = f"m{i}"
        report = dict(BUG_REPORT_FULL, bug_id=bid)
        with patch("backend.services.orchestration_service.TriageAgent") as MT, \
             patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
            MT.return_value.triage.return_value = _triage_resp(bid, "completed")
            ML.return_value.analyze.return_value = _log_resp(bid, "completed")
            OrchestrationService().run_for_bug(report)
    for i in range(3):
        ctx = OrchestrationService().get_context(f"m{i}")
        assert ctx is not None
        assert ctx.bug_id == f"m{i}"


@pytest.mark.safe
def test_combined_context_retrieval():
    report = dict(BUG_REPORT_FULL, bug_id="b8")
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b8", "completed")
        ML.return_value.analyze.return_value = _log_resp("b8", "completed")
        OrchestrationService().run_for_bug(report)
    ctx = OrchestrationService().get_context("b8")
    assert ctx is not None
    assert isinstance(ctx, BugContext)
    assert ctx.bug_id == "b8"


@pytest.mark.safe
def test_missing_context_returns_none():
    assert OrchestrationService().get_context("does-not-exist") is None


@pytest.mark.safe
def test_idempotency_and_force_reprocessing():
    report = dict(BUG_REPORT_FULL, bug_id="b9")
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b9", "completed")
        ML.return_value.analyze.return_value = _log_resp("b9", "completed")
        first = OrchestrationService().run_for_bug(report)
        # second call should not re-run agents
        second = OrchestrationService().run_for_bug(report)
        assert MT.return_value.triage.call_count == 1
        assert ML.return_value.analyze.call_count == 1
        assert first.created_at == second.created_at

    # force reprocessing re-runs
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b9", "completed")
        ML.return_value.analyze.return_value = _log_resp("b9", "completed")
        third = OrchestrationService().run_for_bug(report, force=True)
        assert MT.return_value.triage.call_count == 1
        assert third.updated_at is not None


@pytest.mark.safe
def test_overall_status_both_insufficient():
    report = {"bug_id": "b10", "title": "Bug", "description": "desc", "error_log": "", "stack_trace": "", "severity": "Low"}
    with patch("backend.services.orchestration_service.TriageAgent") as MT, \
         patch("backend.services.orchestration_service.LogAnalysisAgent") as ML:
        MT.return_value.triage.return_value = _triage_resp("b10", "insufficient_data")
        ML.return_value.analyze.return_value = _log_resp("b10", "insufficient_data")
        ctx = OrchestrationService().run_for_bug(report)
    assert ctx.overall_status == "insufficient_data"


# ---------------------------------------------------------------------------
# API integration tests
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_api_normal_submission_and_context_retrieval():
    client = TestClient(app)
    payload = {
        "title": "Crash on login",
        "description": "Application crashes when user logs in.",
        "severity": "High",
        "error_log": "ValueError: bad input",
        "stack_trace": 'File "a.py", line 3, in f\nValueError: bad input',
    }
    r = client.post("/bugs", data=payload)
    assert r.status_code == 200
    bug_id = r.json()["bug_report"]["bug_id"]

    # context should be available (orchestration ran automatically)
    cr = client.get(f"/bug-context/{bug_id}")
    assert cr.status_code == 200
    data = cr.json()
    assert data["bug_id"] == bug_id
    assert "triage_status" in data
    assert "log_analysis_status" in data
    assert "overall_status" in data


@pytest.mark.integration
def test_api_missing_context_returns_404():
    client = TestClient(app)
    r = client.get("/bug-context/does-not-exist-xyz")
    assert r.status_code == 404


@pytest.mark.integration
def test_api_orchestrate_force_reprocessing():
    client = TestClient(app)
    payload = {
        "title": "Crash on login",
        "description": "Application crashes when user logs in.",
        "severity": "High",
        "error_log": "ValueError: bad input",
        "stack_trace": 'File "a.py", line 3, in f\nValueError: bad input',
    }
    r = client.post("/bugs", data=payload)
    assert r.status_code == 200
    bug_id = r.json()["bug_report"]["bug_id"]

    # force reprocess
    fr = client.post(f"/orchestrate/{bug_id}?force=true")
    assert fr.status_code == 200
    assert fr.json()["bug_id"] == bug_id


@pytest.mark.integration
def test_api_existing_endpoints_still_work():
    client = TestClient(app)
    # triage
    tr = client.post("/triage/", json={"title": "t", "description": "crash", "error_log": "x"})
    assert tr.status_code == 200
    # log-analysis
    lr = client.post("/log-analysis/", json={"bug_id": "la1", "error_log": "ValueError: x"})
    assert lr.status_code == 200
    # bugs list
    br = client.get("/bugs")
    assert br.status_code == 200
    # health
    hr = client.get("/health")
    assert hr.status_code == 200
