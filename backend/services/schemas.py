"""Pydantic schemas for the Triage Agent (Milestone 2.1).

Defines structured request/response models for bug triage predictions:
severity, priority, affected component, confidence scores, and reasoning.
"""

from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class ConfidenceScores(BaseModel):
    """Confidence scores for each triage prediction, all in range [0, 1]."""

    severity: float = Field(..., ge=0.0, le=1.0)
    priority: float = Field(..., ge=0.0, le=1.0)
    component: float = Field(..., ge=0.0, le=1.0)


class TriageReasoning(BaseModel):
    """Human-readable explanation for each triage prediction."""

    severity: str
    priority: str
    component: str


class TriageRequest(BaseModel):
    """Input payload for triaging a bug report."""

    bug_id: Optional[str] = Field(default=None, description="Optional bug identifier; generated if omitted.")
    title: str = Field(..., min_length=1, description="Bug title / summary.")
    description: str = Field(..., min_length=1, description="Detailed bug description.")
    error_log: str = Field(default="", description="Optional error log / stack trace excerpt.")
    stack_trace: str = Field(default="", description="Optional full stack trace.")
    product: Optional[str] = Field(default=None, description="Affected product, if known.")
    component: Optional[str] = Field(default=None, description="Affected component, if known.")
    severity: Optional[str] = Field(default=None, description="User-submitted severity (preserved, not overwritten).")
    priority: Optional[str] = Field(default=None, description="User-submitted priority (preserved, not overwritten).")

    @field_validator("title", "description")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Field must not be empty or whitespace-only.")
        return v.strip()


class TriageResponse(BaseModel):
    """Structured triage output returned to the caller."""

    bug_id: str
    predicted_severity: str = Field(..., description="One of: Critical, High, Medium, Low.")
    predicted_priority: str = Field(..., description="One of: P1, P2, P3, P4, P5.")
    affected_component: str
    confidence_scores: ConfidenceScores
    reasoning: TriageReasoning
    analysis_status: str = Field(..., description="completed | partial | insufficient_data.")
    original_severity: Optional[str] = Field(default=None, description="User-submitted severity, preserved.")
    original_priority: Optional[str] = Field(default=None, description="User-submitted priority, preserved.")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class TriageResult(TriageResponse):
    """Stored triage result with internal metadata (not exposed via API directly)."""

    stored_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = Field(default="triage_agent")


# ===========================================================================
# Log Analysis Agent Schemas (Milestone 2.2)
# ===========================================================================

class CodePathFrame(BaseModel):
    """A single stack frame in the probable code path."""

    file: Optional[str] = Field(default=None, description="Source file name (extracted, never invented).")
    class_name: Optional[str] = Field(default=None, description="Class name (extracted or inferred from file path).")
    method: Optional[str] = Field(default=None, description="Method or function name (extracted, never invented).")
    line: Optional[int] = Field(default=None, description="Line number (extracted, never invented).")
    is_application_frame: bool = Field(default=False, description="True if the frame appears to belong to application code rather than a library.")


class DetectedException(BaseModel):
    """A single exception identified in the log."""

    exception_type: str = Field(..., description="Canonical exception type name.")
    raw_match: str = Field(..., description="The exact text matched from the log.")
    is_primary: bool = Field(default=False, description="True if this is the primary/root exception.")
    is_chained: bool = Field(default=False, description="True if this exception appears to be chained/caused by another.")
    position: int = Field(..., description="Order of detection in the log (0-based).")


class LogAnalysisConfidence(BaseModel):
    """Confidence breakdown for log analysis (heuristic extraction completeness score)."""

    overall: float = Field(..., ge=0.0, le=1.0, description="Overall heuristic extraction completeness score.")
    exception_detection: float = Field(..., ge=0.0, le=1.0)
    error_message: float = Field(..., ge=0.0, le=1.0)
    failure_point: float = Field(..., ge=0.0, le=1.0)
    code_path: float = Field(..., ge=0.0, le=1.0)
    format_detection: float = Field(..., ge=0.0, le=1.0)
    extracted_fields: List[str] = Field(default_factory=list, description="Fields successfully extracted from log text.")
    missing_fields: List[str] = Field(default_factory=list, description="Fields that could not be extracted.")


class LogAnalysisRequest(BaseModel):
    """Input payload for log analysis."""

    bug_id: Optional[str] = Field(default=None, description="Optional bug identifier; generated if omitted.")
    description: Optional[str] = Field(default="", description="Optional bug description.")
    error_log: str = Field(default="", description="Optional error log text.")
    stack_trace: str = Field(default="", description="Optional stack trace text.")
    raw_log: str = Field(default="", description="Optional full log content (may be long).")


class LogAnalysisResponse(BaseModel):
    """Structured log analysis output."""

    bug_id: str
    exception_type: Optional[str] = Field(default=None, description="Primary exception type, or null if none detected.")
    detected_exceptions: List[DetectedException] = Field(default_factory=list, description="All identifiable exceptions in order.")
    error_message: Optional[str] = Field(default=None, description="Main error message extracted from log.")
    supporting_messages: List[str] = Field(default_factory=list, description="Additional relevant messages from the log.")
    failure_file: Optional[str] = Field(default=None, description="Source file where failure occurred (extracted, never invented).")
    failure_class: Optional[str] = Field(default=None, description="Class name where failure occurred.")
    failure_method: Optional[str] = Field(default=None, description="Method or function name where failure occurred.")
    failure_line: Optional[int] = Field(default=None, description="Line number where failure occurred.")
    probable_code_path: List[CodePathFrame] = Field(default_factory=list, description="Ordered stack frames from innermost to outermost.")
    log_format_detected: str = Field(..., description="python_traceback | java_stack_trace | application_log | unknown.")
    confidence: LogAnalysisConfidence
    analysis_reasoning: str
    analysis_status: str = Field(..., description="completed | partial | insufficient_data.")
    storage_status: str = Field(..., description="stored_in_mongodb | retained_in_memory | storage_failed.")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ===========================================================================
# Duplicate Detection Agent Schemas (Milestone 2.5)
# ===========================================================================

class DuplicateCandidate(BaseModel):
    """A single candidate duplicate bug report."""

    bug_id: str
    description: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)
    severity: Optional[str] = Field(default=None)
    priority: Optional[str] = Field(default=None)
    component: Optional[str] = Field(default=None)
    project: Optional[str] = Field(default=None)
    is_duplicate: bool = Field(default=False, description="True if similarity_score >= threshold.")
    classification: str = Field(default="New/Unmatched", description="Potential Duplicate | Related Issue | New/Unmatched.")
    match_explanation: str = Field(default="", description="Evidence-based explanation of the match.")
    historical_resolution: Optional[str] = Field(default=None, description="Historical resolution status from CSV, if available.")


class DuplicateDetectionRequest(BaseModel):
    """Input payload for duplicate detection."""

    bug_id: Optional[str] = Field(default=None)
    title: str = Field(default="", description="Bug title.")
    description: str = Field(default="", description="Bug description.")
    error_log: str = Field(default="")
    stack_trace: str = Field(default="")
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    predicted_component: Optional[str] = Field(default=None, description="Predicted component from Triage for re-ranking.")


class DuplicateDetectionResponse(BaseModel):
    """Structured duplicate detection output."""

    bug_id: str
    is_duplicate: bool
    duplicate_count: int
    candidates: List[DuplicateCandidate]
    similarity_threshold: float
    analysis_status: str = Field(..., description="completed | insufficient_data.")
    storage_status: str = Field(..., description="stored_in_mongodb | retained_in_memory | storage_failed.")
    overall_classification: str = Field(default="New/Unmatched", description="Potential Duplicate Found | Related Issues Found | New/Unmatched.")
    reasoning: Optional[str] = Field(default=None, description="Overall reasoning summary.")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ===========================================================================
# Multi-Agent Orchestration Schemas (Milestone 2.3)
# ===========================================================================

class AgentRunStatus(BaseModel):
    """Execution status of a single agent within the orchestration pipeline."""

    status: str = Field(
        ...,
        description="completed | partial | insufficient_data | failed | skipped.",
    )
    error: Optional[str] = Field(
        default=None,
        description="Truncated, non-sensitive error message when status is 'failed'.",
    )


class BugContext(BaseModel):
    """Combined bug context produced by the M2.3 orchestration pipeline.

    Reuses the existing TriageResponse and LogAnalysisResponse without
    duplicating their fields. Designed to be consumed by Milestone 3 agents.
    """

    bug_id: str
    title: Optional[str] = Field(default=None)
    description: Optional[str] = Field(default=None)
    error_log: Optional[str] = Field(default=None)
    stack_trace: Optional[str] = Field(default=None)
    triage: Optional[TriageResponse] = Field(default=None)
    log_analysis: Optional[LogAnalysisResponse] = Field(default=None)
    duplicate_detection: Optional["DuplicateDetectionResponse"] = Field(default=None)
    root_cause: Optional["RootCauseResponse"] = Field(default=None)
    remediation: Optional["RemediationResponse"] = Field(default=None)
    triage_status: AgentRunStatus
    log_analysis_status: AgentRunStatus
    duplicate_detection_status: AgentRunStatus = Field(
        default_factory=lambda: AgentRunStatus(status="skipped")
    )
    root_cause_status: AgentRunStatus = Field(
        default_factory=lambda: AgentRunStatus(status="skipped")
    )
    remediation_status: AgentRunStatus = Field(
        default_factory=lambda: AgentRunStatus(status="skipped")
    )
    overall_status: str = Field(
        ...,
        description="completed | partial | insufficient_data | failed.",
    )
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: Optional[str] = Field(default=None)




# ===========================================================================
# Defect Analytics Schemas (Milestone 4.1)
# ===========================================================================

class AnalyticsOverview(BaseModel):
    historical_total: int = 0
    submitted_total: int = 0
    combined_total: int = 0
    severity_counts: Dict[str, int] = Field(default_factory=dict)
    priority_counts: Dict[str, int] = Field(default_factory=dict)
    resolution_counts: Dict[str, int] = Field(default_factory=dict)
    data_source: str = "historical_csv"

class AnalyticsDistributions(BaseModel):
    severity_counts: Dict[str, int] = Field(default_factory=dict)
    priority_counts: Dict[str, int] = Field(default_factory=dict)
    component_counts: Dict[str, int] = Field(default_factory=dict)
    resolution_counts: Dict[str, int] = Field(default_factory=dict)
    exception_counts: Dict[str, int] = Field(default_factory=dict)
    top_themes: List[str] = Field(default_factory=list)

class AnalyticsTrends(BaseModel):
    monthly_counts: Dict[str, int] = Field(default_factory=dict)
    weekly_counts: Dict[str, int] = Field(default_factory=dict)

# ===========================================================================
# Knowledge Base Ingestion Schemas (Milestone 4.2)
# ===========================================================================

class KnowledgeIngestRequest(BaseModel):
    bug_id: str
    title: str = ""
    description: str
    component: str
    severity: str = "Unknown"
    priority: Optional[str] = None
    resolution_status: str
    root_cause: str
    resolution: str
    confirmed_fix: str
    approved: bool = False

class KnowledgeValidationResponse(BaseModel):
    valid: bool = False
    errors: List[str] = Field(default_factory=list)
    already_ingested: bool = False
    semantic_warning: Optional[str] = None

class KnowledgeIngestResponse(BaseModel):
    ingested: bool = False
    bug_id: str = ""
    status: str = ""
    message: str = ""

class RemediationRecommendation(BaseModel):
    """A single remediation recommendation."""

    recommendation_id: str
    title: str
    action_steps: List[str] = Field(default_factory=list)
    related_component: Optional[str] = Field(default=None)
    evidence_sources: List[str] = Field(default_factory=list, description="historical | best_practice | agent_reasoning.")
    supporting_evidence: List[str] = Field(default_factory=list, description="Historical bug IDs, upstream findings, or best-practice basis.")
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    reasoning: str = Field(default="")
    recommendation_type: str = Field(default="fix", description="debugging | fix | preventive.")
    status: str = Field(default="proposed", description="proposed | insufficient_evidence.")


class RemediationRequest(BaseModel):
    """Input payload for remediation agent."""

    bug_id: Optional[str] = Field(default=None)
    title: str = Field(default="")
    description: str = Field(default="")
    error_log: str = Field(default="")
    stack_trace: str = Field(default="")
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.60, ge=0.0, le=1.0)


class RemediationResponse(BaseModel):
    """Structured remediation output."""

    bug_id: str
    recommendations: List[RemediationRecommendation] = Field(default_factory=list)
    overall_status: str = Field(..., description="completed | partial | insufficient_evidence.")
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    reasoning: str = Field(default="")
    limitations: str = Field(default="")
    storage_status: str = Field(..., description="stored_in_mongodb | retained_in_memory | storage_failed.")

class SupportingEvidence(BaseModel):
    """A single retrieved historical defect record used as evidence."""
    historical_bug_id: str = Field(..., description="Historical bug identifier from ChromaDB.")
    description_snippet: str = Field(..., description="Truncated description text from the historical record.")
    affected_component: Optional[str] = Field(default=None, description="Component from historical metadata.")
    severity: Optional[str] = Field(default=None, description="Severity from historical metadata.")
    priority: Optional[str] = Field(default=None, description="Priority from historical metadata.")
    distance: float = Field(..., ge=0.0, description="ChromaDB distance value (lower = more similar).")
    previous_resolution: Optional[str] = Field(default=None, description="Resolution from bugs_final.csv, or null if unavailable.")
    source_project: Optional[str] = Field(default=None, description="Source project from historical metadata.")
    historical_root_cause: Optional[str] = Field(default=None, description="Root cause from ingested knowledge record, or null if unavailable.")
    historical_resolution_text: Optional[str] = Field(default=None, description="Resolution/fix text from ingested knowledge record, or null if unavailable.")

class RootCauseHypothesis(BaseModel):
    """A single deterministic root cause hypothesis generated from evidence."""
    hypothesis_id: str = Field(..., description="Sequential identifier (e.g., H1, H2).")
    cause_description: str = Field(..., description="Human-readable probable cause derived from evidence.")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Heuristic confidence score for this hypothesis.")
    supporting_evidence_ids: List[str] = Field(default_factory=list, description="historical_bug_ids supporting this hypothesis.")
    reasoning: str = Field(..., description="Explanation of how the hypothesis was derived from evidence.")

class RootCauseRequest(BaseModel):
    """Input payload for root cause analysis."""
    bug_id: Optional[str] = Field(default=None, description="Optional bug identifier; generated if omitted.")
    title: Optional[str] = Field(default="", description="Bug title / summary.")
    description: Optional[str] = Field(default="", description="Detailed bug description.")
    error_log: str = Field(default="", description="Optional error log text.")
    stack_trace: str = Field(default="", description="Optional stack trace text.")
    top_k: int = Field(default=5, ge=1, le=10, description="Number of historical records to retrieve.")

class RootCauseResponse(BaseModel):
    """Structured root cause analysis output."""
    bug_id: str
    status: str = Field(..., description="completed | partial | insufficient_data | failed.")
    root_cause_hypotheses: List[RootCauseHypothesis] = Field(default_factory=list, description="Generated root cause hypotheses.")
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Overall heuristic confidence score.")
    supporting_evidence: List[SupportingEvidence] = Field(default_factory=list, description="Retrieved historical evidence records.")
    historical_bug_references: List[str] = Field(default_factory=list, description="List of historical bug IDs retrieved.")
    reasoning: str = Field(..., description="Agent reasoning explaining evidence-to-hypothesis derivation.")
    limitations: str = Field(..., description="Known limitations of this analysis.")
    storage_status: str = Field(..., description="stored_in_mongodb | retained_in_memory | storage_failed.")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())