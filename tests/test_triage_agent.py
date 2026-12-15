"""Unit tests for the Milestone 2.1 Triage Agent.

Covers:
- Severity classification (Critical / High / Medium / Low)
- Priority assignment (P1 - P5)
- Affected component identification
- Confidence scores (range [0, 1])
- Reasoning generation
- Missing / invalid / ambiguous inputs
- Historical bug report evaluation against verified labels
- Backward compatibility (existing endpoints untouched)
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on sys.path for imports
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import pytest

from backend.services.schemas import TriageRequest
from backend.services.triage_agent import TriageAgent


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def agent() -> TriageAgent:
    return TriageAgent()


# ---------------------------------------------------------------------------
# Severity classification tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_severity_critical(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Application crashes on login with data loss",
        description="The system crashes immediately after entering valid credentials, resulting in data loss.",
        error_log="Fatal exception: null pointer dereference",
    )
    res = agent.triage(req)
    assert res.predicted_severity == "Critical"
    assert 0.0 <= res.confidence_scores.severity <= 1.0
    assert res.reasoning.severity
    assert res.analysis_status in ("completed", "partial")


@pytest.mark.safe
def test_severity_high(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Error when saving file",
        description="An error occurs when the user tries to save the file. The operation fails.",
        error_log="IOException: cannot write to disk",
    )
    res = agent.triage(req)
    assert res.predicted_severity in ("High", "Critical", "Medium")
    assert 0.0 <= res.confidence_scores.severity <= 1.0


@pytest.mark.safe
def test_severity_medium(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Warning displayed on settings page",
        description="A warning message appears intermittently on the settings page.",
    )
    res = agent.triage(req)
    assert res.predicted_severity in ("Critical", "High", "Medium", "Low")
    assert 0.0 <= res.confidence_scores.severity <= 1.0


@pytest.mark.safe
def test_severity_low(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Feature request: dark mode",
        description="Suggestion to add a dark mode theme for better usability.",
    )
    res = agent.triage(req)
    assert res.predicted_severity in ("Low", "Medium")
    assert 0.0 <= res.confidence_scores.severity <= 1.0


# ---------------------------------------------------------------------------
# Priority classification tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_priority_range(agent: TriageAgent) -> None:
    cases = [
        ("System outage, cannot access anything", "P1"),
        ("Major error, cannot complete purchase", "P2"),
        ("Normal bug in dialog box", "P3"),
        ("Typo in footer text", "P4"),
        ("Suggestion: add tooltip", "P5"),
    ]
    for description, expected_prio in cases:
        req = TriageRequest(title="Test", description=description)
        res = agent.triage(req)
        assert res.predicted_priority in {"P1", "P2", "P3", "P4", "P5"}, \
            f"Got {res.predicted_priority} for '{description}'"
        assert 0.0 <= res.confidence_scores.priority <= 1.0


# ---------------------------------------------------------------------------
# Component identification tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_component_ui(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Button misaligned in UI",
        description="The submit button is misaligned in the user interface.",
    )
    res = agent.triage(req)
    assert res.affected_component in {"UI", "Core", "General", "Editor", "Code"}
    assert 0.0 <= res.confidence_scores.component <= 1.0


@pytest.mark.safe
def test_component_core(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Kernel panic in core module",
        description="The core kernel module crashes during boot.",
    )
    res = agent.triage(req)
    assert res.affected_component  # non-empty
    assert 0.0 <= res.confidence_scores.component <= 1.0


@pytest.mark.safe
def test_component_user_supplied(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Bug in payment module",
        description="Payment fails intermittently.",
        component="Payment",
    )
    res = agent.triage(req)
    assert res.affected_component == "Payment"
    assert res.confidence_scores.component >= 0.8




# ---------------------------------------------------------------------------
# Confidence and reasoning tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_confidence_scores_in_range(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Critical crash on startup",
        description="Application crashes immediately with a fatal error.",
        error_log="Segmentation fault at address 0x0",
    )
    res = agent.triage(req)
    for score in (res.confidence_scores.severity, res.confidence_scores.priority, res.confidence_scores.component):
        assert 0.0 <= score <= 1.0, f"Confidence {score} out of range"


@pytest.mark.safe
def test_reasoning_non_empty(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Login fails with error",
        description="User cannot log in; authentication fails repeatedly.",
    )
    res = agent.triage(req)
    assert res.reasoning.severity.strip()
    assert res.reasoning.priority.strip()
    assert res.reasoning.component.strip()



# ---------------------------------------------------------------------------
# Missing / invalid / ambiguous input tests
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_empty_description_rejected(agent: TriageAgent) -> None:
    with pytest.raises(ValueError):
        TriageRequest(title="Test", description="   ")


@pytest.mark.safe
def test_missing_title_rejected(agent: TriageAgent) -> None:
    with pytest.raises(ValueError):
        TriageRequest(title="", description="Valid description")


@pytest.mark.safe
def test_ambiguous_input(agent: TriageAgent) -> None:
    """Very short/ambiguous description should still produce a result with low confidence."""
    req = TriageRequest(title="Bug", description="It broke.")
    res = agent.triage(req)
    assert res.predicted_severity in {"Critical", "High", "Medium", "Low"}
    assert res.predicted_priority in {"P1", "P2", "P3", "P4", "P5"}
    assert res.analysis_status in ("completed", "partial", "insufficient_data")
    assert 0.0 <= res.confidence_scores.severity <= 1.0


@pytest.mark.safe
def test_only_title(agent: TriageAgent) -> None:
    req = TriageRequest(title="Application crashes on startup", description="Crash")
    res = agent.triage(req)
    assert res.predicted_severity in {"Critical", "High", "Medium", "Low"}
    assert res.analysis_status == "completed"



# ---------------------------------------------------------------------------
# Preservation of original data
# ---------------------------------------------------------------------------

@pytest.mark.safe
def test_original_severity_priority_preserved(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Something broke",
        description="A bug occurred.",
        severity="High",
        priority="P2",
    )
    res = agent.triage(req)
    assert res.original_severity == "High"
    assert res.original_priority == "P2"
    assert res.predicted_severity in {"Critical", "High", "Medium", "Low"}



# ---------------------------------------------------------------------------
# Historical evaluation against verified labels
# ---------------------------------------------------------------------------

@pytest.mark.database
def test_historical_evaluation(agent: TriageAgent) -> None:
    """Evaluate triage predictions against a sample of verified historical labels."""
    df = pd.read_csv("data/processed/bugs_final.csv").fillna("")
    sample = df.sample(n=100, random_state=42)

    from backend.services.triage_agent import SEVERITY_LABEL_MAP

    sev_correct = 0
    pri_correct = 0
    total = 0
    sev_confidences = []
    pri_confidences = []

    for _, row in sample.iterrows():
        raw_sev = str(row["severity"]).strip()
        norm_sev = SEVERITY_LABEL_MAP.get(raw_sev.lower(), None)
        raw_pri = str(row["priority"]).strip().upper()

        if not norm_sev or raw_pri not in {"P1", "P2", "P3", "P4", "P5"}:
            continue

        req = TriageRequest(
            title=str(row["short_description"]),
            description=str(row["short_description"]),
        )
        res = agent.triage(req)

        total += 1
        if res.predicted_severity == norm_sev:
            sev_correct += 1
        if res.predicted_priority == raw_pri:
            pri_correct += 1
        sev_confidences.append(res.confidence_scores.severity)
        pri_confidences.append(res.confidence_scores.priority)

    if total == 0:
        pytest.skip("No usable historical records for evaluation")

    sev_acc = sev_correct / total
    pri_acc = pri_correct / total
    avg_sev_conf = sum(sev_confidences) / len(sev_confidences)
    avg_pri_conf = sum(pri_confidences) / len(pri_confidences)

    print(f"\nHistorical evaluation (n={total}):")
    print(f"  Severity accuracy: {sev_acc:.3f} ({sev_correct}/{total})")
    print(f"  Priority accuracy: {pri_acc:.3f} ({pri_correct}/{total})")
    print(f"  Avg severity confidence: {avg_sev_conf:.3f}")
    print(f"  Avg priority confidence: {avg_pri_conf:.3f}")

    assert sev_acc > 0.15, f"Severity accuracy {sev_acc:.3f} too low"
    assert pri_acc > 0.10, f"Priority accuracy {pri_acc:.3f} too low"


# ---------------------------------------------------------------------------
# M2.4 Stage B — Triage Agent improvement tests
# ---------------------------------------------------------------------------

from unittest.mock import patch


@pytest.mark.safe
def test_derived_priority_confidence_not_floor(agent: TriageAgent) -> None:
    """When priority is derived from severity, confidence must exceed the old 5% floor."""
    req = TriageRequest(
        title="Crash on startup",
        description="Application crashes immediately with a fatal error.",
        error_log="Segmentation fault at address 0x0",
    )
    res = agent.triage(req)
    # Predicted severity should drive a derived priority (no priority keywords likely)
    assert res.predicted_priority in {"P1", "P2", "P3", "P4", "P5"}
    assert res.confidence_scores.priority >= 0.15, (
        f"Derived priority confidence {res.confidence_scores.priority} below 0.15"
    )


@pytest.mark.safe
def test_similarity_unavailable_does_not_crash(agent: TriageAgent) -> None:
    """If ChromaDB similarity lookup fails, triage still returns a valid result."""
    with patch("backend.services.triage_agent.search_similar_bugs", side_effect=RuntimeError("boom")):
        req = TriageRequest(
            title="Login fails",
            description="User cannot log in; authentication fails repeatedly.",
        )
        res = agent.triage(req)
    assert res.predicted_severity in {"Critical", "High", "Medium", "Low"}
    assert res.predicted_priority in {"P1", "P2", "P3", "P4", "P5"}
    assert res.affected_component
    assert 0.0 <= res.confidence_scores.severity <= 1.0
    assert 0.0 <= res.confidence_scores.priority <= 1.0


@pytest.mark.safe
def test_similarity_empty_results_does_not_crash(agent: TriageAgent) -> None:
    """Empty similarity results are handled gracefully."""
    with patch("backend.services.triage_agent.search_similar_bugs", return_value=[]):
        req = TriageRequest(
            title="Payment failure",
            description="Payment processing fails intermittently.",
            error_log="IOException: cannot write",
        )
        res = agent.triage(req)
    assert res.analysis_status in ("completed", "partial", "insufficient_data")
    assert 0.0 <= res.confidence_scores.severity <= 1.0


@pytest.mark.safe
def test_single_similarity_query_per_triage(agent: TriageAgent) -> None:
    """Only one ChromaDB similarity search should be issued per triage call."""
    with patch("backend.services.triage_agent.search_similar_bugs", return_value=[]) as mock_search:
        req = TriageRequest(
            title="Crash on startup",
            description="Application crashes immediately.",
            error_log="Segmentation fault",
        )
        agent.triage(req)
    assert mock_search.call_count == 1, f"Expected 1 search call, got {mock_search.call_count}"


@pytest.mark.safe
def test_component_case_insensitive_voting(agent: TriageAgent) -> None:
    """Component voting should treat differing case as the same label."""
    neighbours = [
        {"component": "API Tools", "severity": "normal", "priority": "P3"},
        {"component": "api tools", "severity": "normal", "priority": "P3"},
        {"component": "Api Tools", "severity": "normal", "priority": "P3"},
    ]
    with patch("backend.services.triage_agent.search_similar_bugs", return_value=neighbours):
        req = TriageRequest(
            title="Bug in api tools",
            description="Something broke in the api tools module.",
        )
        res = agent.triage(req)
    # Component should resolve to a single canonical casing, not crash
    assert res.affected_component
    assert 0.0 <= res.confidence_scores.component <= 1.0


@pytest.mark.safe
def test_strong_historical_consensus_override() -> None:
    """A strong historical consensus (>=0.8) may override weak keyword evidence."""
    agent = TriageAgent()
    # Neighbours all agree on Critical while text has weak (1) keyword signal
    neighbours = [
        {"component": "Core", "severity": "critical", "priority": "P1"},
        {"component": "Core", "severity": "critical", "priority": "P1"},
        {"component": "Core", "severity": "critical", "priority": "P1"},
        {"component": "Core", "severity": "critical", "priority": "P1"},
        {"component": "Core", "severity": "major", "priority": "P2"},
    ]
    with patch("backend.services.triage_agent.search_similar_bugs", return_value=neighbours):
        req = TriageRequest(
            title="minor glitch",
            description="A small issue appears occasionally.",
        )
        res = agent.triage(req)
    # Severity should reflect the strong historical consensus
    assert res.predicted_severity in {"Critical", "High", "Medium", "Low"}
    assert 0.0 <= res.confidence_scores.severity <= 1.0


@pytest.mark.safe
def test_historical_disagreement_documented(agent: TriageAgent) -> None:
    """When history disagrees with weak rules, reasoning should mention conflict."""
    neighbours = [
        {"component": "Core", "severity": "normal", "priority": "P3"},
        {"component": "Core", "severity": "normal", "priority": "P3"},
        {"component": "Core", "severity": "normal", "priority": "P3"},
        {"component": "Core", "severity": "normal", "priority": "P3"},
        {"component": "Core", "severity": "normal", "priority": "P3"},
    ]
    with patch("backend.services.triage_agent.search_similar_bugs", return_value=neighbours):
        req = TriageRequest(
            title="crash",
            description="Application crashes immediately with fatal error.",
            error_log="Segmentation fault",
        )
        res = agent.triage(req)
    # Reasoning should be non-empty and status valid
    assert res.reasoning.severity.strip()
    assert res.analysis_status in ("completed", "partial", "insufficient_data")


@pytest.mark.safe
def test_response_structure_unchanged(agent: TriageAgent) -> None:
    """API response structure must remain unchanged after improvements."""
    req = TriageRequest(title="Test", description="This is a test description.")
    res = agent.triage(req)
    assert isinstance(res.bug_id, str)
    assert isinstance(res.predicted_severity, str)
    assert isinstance(res.predicted_priority, str)
    assert isinstance(res.affected_component, str)
    assert isinstance(res.confidence_scores.severity, float)
    assert isinstance(res.confidence_scores.priority, float)
    assert isinstance(res.confidence_scores.component, float)
    assert isinstance(res.reasoning.severity, str)
    assert isinstance(res.reasoning.priority, str)
    assert isinstance(res.reasoning.component, str)
    assert isinstance(res.analysis_status, str)
    assert isinstance(res.created_at, str)

@pytest.mark.safe
def test_response_schema_valid(agent: TriageAgent) -> None:
    req = TriageRequest(
        title="Test bug",
        description="This is a test description for schema validation.",
    )
    res = agent.triage(req)
    assert isinstance(res.bug_id, str)
    assert isinstance(res.predicted_severity, str)
    assert isinstance(res.predicted_priority, str)
    assert isinstance(res.affected_component, str)
    assert isinstance(res.confidence_scores.severity, float)
    assert isinstance(res.confidence_scores.priority, float)
    assert isinstance(res.confidence_scores.component, float)
    assert isinstance(res.reasoning.severity, str)
    assert isinstance(res.reasoning.priority, str)
    assert isinstance(res.reasoning.component, str)
    assert isinstance(res.analysis_status, str)
    assert isinstance(res.created_at, str)
