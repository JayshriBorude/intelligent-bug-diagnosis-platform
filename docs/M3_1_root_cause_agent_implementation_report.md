# M3.1 Root Cause Agent Implementation Report

## 1. Project Overview
BugSense – Intelligent Bug Diagnosis Platform with Fix Recommendation Assistance. M3.1 adds a Root Cause Agent using RAG over historical ChromaDB records.

## 2. Milestone 3.1 Objective
Implement a deterministic, evidence-based Root Cause Agent that reuses historical defect records, enriches them with CSV resolutions, generates hypotheses, computes heuristic confidence, and stores results.

## 3. Existing Architecture Reused
- knowledge_base.search_similar_bugs (ChromaDB)
- Sentence Transformers embeddings (via knowledge_base)
- BugContext via OrchestrationService (optional reuse)
- MongoDB/in-memory storage pattern
- FastAPI router conventions

## 4. Technology Stack
Python, FastAPI, Pydantic, ChromaDB, Sentence Transformers, MongoDB (optional), stdlib csv.

## 5. Root Cause Agent Architecture
Single agent class `RootCauseAgent` with `analyze`, `store_result`, `get_stored_result`. Helper functions: `_load_resolutions`, `_similarity_relevance`, `_compute_confidence`, `_generate_hypotheses`.

## 6. RAG Workflow
1. Build query from title/description/component/exception/error message.
2. Retrieve top-k similar bugs via search_similar_bugs.
3. Enrich with resolutions from bugs_final.csv.
4. Generate hypotheses from component/exception patterns.
5. Compute confidence.
6. Store result.

## 7. Historical Resolution Retrieval
Read-only CSV lookup by bug_id from data/processed/bugs_final.csv (project-root-relative). Missing file or malformed rows handled gracefully.

## 8. Root Cause Hypothesis Generation
Deterministic hypotheses based on component frequency, exception frequency, and resolution consistency. No LLM. Returns "Insufficient Evidence" style low-confidence when inadequate.

## 9. Confidence Score Calculation
0.30*similarity_relevance + 0.25*component_agreement + 0.20*exception_agreement + 0.15*record_agreement + 0.10*resolution_consistency, clamped 0.05-0.95.

## 10. Structured Pydantic Schemas
SupportingEvidence, RootCauseHypothesis, RootCauseRequest, RootCauseResponse in backend/services/schemas.py.

## 11. API Endpoints
- POST /root-cause/ -> 200 RootCauseResponse
- GET /root-cause/{bug_id} -> 200 or 404
- GET /root-cause/ -> 200 list

## 12. MongoDB Storage
MongoDB root_cause_results collection when MONGODB_URL set; in-memory fallback otherwise.

## 13. Testing and Validation Results
Tests run: 55 passed, 0 failed, 1 warning (pytest deprecation). Command: python -m pytest tests/test_root_cause_agent.py tests/test_triage_agent.py tests/test_orchestration.py tests/test_m2_4_triage_eval.py tests/test_m2_4_log_analysis_eval.py -q

## 14. Backward Compatibility
Existing /bugs endpoints and M2 agents unchanged; all M2 tests pass.

## 15. Limitations
- No log_analysis_agent test file present (not run).
- ChromaDB distance metric is squared L2; similarity uses 1-distance per spec.
- Confidence is heuristic, not calibrated.

## 16. Conclusion
M3.1 implemented and validated. No protected files modified.
