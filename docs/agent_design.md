# Agent Design — BugSense

## Overview

BugSense uses five deterministic, heuristic agents. No LLM, LangChain, LangGraph, or React is used. Agents are sequential and independently fail-safe. Each agent reuses existing ChromaDB retrieval (`search_similar_bugs`) and historical CSV data (`bugs_final.csv`).

## 1. Triage Agent (`backend/services/triage_agent.py`)

- **Purpose:** Classify incoming bug reports by severity, priority, and affected component.
- **Inputs:** `TriageRequest` (title, description, error_log, stack_trace, product, component, severity, priority).
- **Outputs:** `TriageResponse` (predicted_severity, predicted_priority, affected_component, confidence_scores, reasoning, analysis_status).
- **Method:** Rule-based keyword matching + ChromaDB neighbour voting. Severity labels: Critical/High/Medium/Low. Priority: P1–P5.
- **Confidence:** `0.6 * rule_strength + 0.4 * similarity_agreement`, clamped [0.05, 0.95].
- **Storage:** MongoDB `triage_results` or in-memory `_local_results`.

## 2. Log Analysis Agent (`backend/services/log_analysis_agent.py`)

- **Purpose:** Extract structured failure information from error logs and stack traces.
- **Inputs:** `LogAnalysisRequest` (description, error_log, stack_trace, raw_log).
- **Outputs:** `LogAnalysisResponse` (exception_type, detected_exceptions, error_message, failure_file, failure_class, failure_method, failure_line, probable_code_path, log_format_detected, confidence, analysis_status).
- **Method:** Regex-based parsing. Supports Python tracebacks, Java stack traces, and application logs.
- **Confidence:** Heuristic extraction completeness (exception, message, failure point, code path, format detection).
- **Storage:** MongoDB `log_analysis_results` or in-memory `_local_results`.

## 3. Duplicate Detection Agent (`backend/services/duplicate_detection_agent.py`)

- **Purpose:** Find historically similar bug reports and flag potential duplicates.
- **Inputs:** `DuplicateDetectionRequest` (title, description, error_log, stack_trace, top_k, similarity_threshold, predicted_component).
- **Outputs:** `DuplicateDetectionResponse` (is_duplicate, duplicate_count, candidates, overall_classification, reasoning).
- **Method:** Semantic search via ChromaDB + SentenceTransformers. Cosine similarity = `1 - distance/2` (empirically verified). Threshold: ≥0.85 = Potential Duplicate, ≥0.60 = Related Issue, <0.60 = New/Unmatched.
- **Component-aware re-ranking:** Candidates sorted by component agreement first, then similarity.
- **Storage:** MongoDB `duplicate_detection_results` or in-memory `_local_results`.

## 4. Root Cause Agent (`backend/services/root_cause_agent.py`)

- **Purpose:** Generate deterministic root cause hypotheses from historical evidence.
- **Inputs:** `RootCauseRequest` (title, description, error_log, stack_trace, top_k).
- **Outputs:** `RootCauseResponse` (status, root_cause_hypotheses, confidence_score, supporting_evidence, historical_bug_references, reasoning, limitations).
- **Method:** Retrieves similar bugs from ChromaDB, enriches with CSV resolution status and ingested KB metadata (root_cause, resolution). Generates hypotheses from component/exception patterns and historical resolutions.
- **Confidence:** `0.30*similarity + 0.25*component + 0.20*exception + 0.15*record + 0.10*resolution`, clamped [0.05, 0.95].
- **Storage:** MongoDB `root_cause_results` or in-memory `_local_results`.

## 5. Remediation Agent (`backend/services/remediation_agent.py`)

- **Purpose:** Generate actionable fix recommendations from historical evidence and best practices.
- **Inputs:** `RemediationRequest` (title, description, error_log, stack_trace, top_k).
- **Outputs:** `RemediationResponse` (recommendations with evidence_sources, supporting_evidence, confidence_score, reasoning).
- **Method:** Retrieves similar bugs, prefers component-matching records. Generates up to 4 recommendations: historical investigation (R1), ingested KB fix (R1b), exception handling (R2), root-cause prevention (R3), duplicate leverage (R4). Labels evidence as historical/best_practice/agent_reasoning.
- **Confidence:** Heuristic, clamped [0.05, 0.95]. No fabricated code patches.
- **Storage:** MongoDB `remediation_results` or in-memory `_local_results`.

## Orchestration Flow

`OrchestrationService.run_for_bug()` (backend/services/orchestration_service.py):
1. Triage → 2. Log Analysis → 3. Duplicate Detection → 4. Root Cause → 5. Remediation
- Each step is independently fail-safe (failure in one does not block others).
- Partial BugContext stored between stages for downstream agents.
- Final BugContext stored in MongoDB `bug_contexts` or in-memory `_bug_contexts`.
- Overall status: `completed` if triage+log+dup+rc+rem all completed/skipped; otherwise `partial`.

## Data Flow

```
User submits bug (POST /bugs)
  → OrchestrationService.run_for_bug()
    → TriageAgent.analyze() → ChromaDB search
    → LogAnalysisAgent.analyze() → regex parsing
    → DuplicateDetectionAgent.analyze() → ChromaDB search
    → RootCauseAgent.analyze() → ChromaDB search + CSV lookup + KB metadata
    → RemediationAgent.analyze() → ChromaDB search + CSV lookup
  → BugContext stored (MongoDB or in-memory)
  → GET /bug-context/{bug_id} returns combined result
```

## Knowledge Base (ChromaDB)

- Collection: `historical_bug_reports` (~21,500 records)
- Embedding model: `all-MiniLM-L6-v2` (384 dimensions, normalized)
- Historical source: `data/processed/bugs_final.csv` (Eclipse, Mozilla, NetBeans, OpenOffice)
- Ingestion: `POST /knowledge/ingest` (M4.2) adds curated resolved bugs with root_cause/resolution metadata
- Retrieval: `search_similar_bugs(query, top_k)` returns bug_id, component, severity, priority, description, distance, root_cause, resolution, resolution_status, source, source_project