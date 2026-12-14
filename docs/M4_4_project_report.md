# M4.4 Project Report — BugSense

## Abstract

BugSense is an Intelligent Bug Diagnosis Platform with Fix Recommendation Assistance. It analyzes software bug reports using five deterministic, heuristic AI agents (Triage, Log Analysis, Duplicate Detection, Root Cause, Remediation) that retrieve similar historical defects from a ChromaDB vector store (~21,500 records) and provide structured diagnosis and fix recommendations. No LLM or generative AI is used. The system is built with FastAPI, a static HTML/JS frontend, MongoDB for persistence, and SentenceTransformers for embeddings.

## Introduction

BugSense automates the initial diagnosis of software bug reports by classifying severity/priority, parsing error logs, detecting duplicates, identifying root causes, and recommending fixes — all using historical defect data and deterministic heuristics.

## Problem Statement

Manual bug triage and diagnosis is time-consuming. Developers must read bug reports, search historical issues, parse stack traces, and determine root causes and fixes. BugSense automates this initial analysis using semantic similarity to historical defects.

## Objectives

1. Automate bug triage (severity, priority, component).
2. Parse error logs and stack traces into structured data.
3. Detect duplicate or related historical bugs.
4. Generate root cause hypotheses from historical evidence.
5. Provide actionable fix recommendations.
6. Persist all results for later review.

## Existing and Proposed Systems

- **Existing (proposed in design docs):** React frontend, Gemini LLM, LangChain RAG, LangGraph orchestration, document chunking.
- **Actual implementation:** Static HTML/JS frontend, no LLM, direct ChromaDB retrieval (no generation), custom sequential orchestration, one document per historical bug.

## System Architecture

See `docs/system_architecture.md` (M1.2 proposed + M4.4 as-built). Key components: FastAPI backend, 5 agents, MongoDB (bug_reports, bug_contexts, per-agent results), ChromaDB (historical_bug_reports), SentenceTransformers embeddings.

## Technology Stack

See `docs/tech_stack.md`. Actual stack: Python 3.12, FastAPI, Uvicorn, PyMongo, ChromaDB, SentenceTransformers, Pydantic, python-dotenv, static HTML/JS/CSS. No React, no LLM, no LangChain/LangGraph.

## Five AI Agents

See `docs/agent_design.md` for full details. Summary: Triage (classification), Log Analysis (parsing), Duplicate Detection (semantic similarity), Root Cause (hypotheses), Remediation (fix recommendations). All deterministic, no LLM.

## Multi-Agent Orchestration

Sequential execution in `OrchestrationService.run_for_bug()`: Triage → Log Analysis → Duplicate Detection → Root Cause → Remediation. Each step independently fail-safe. Partial BugContext stored between stages. Overall status: completed/partial/insufficient_data/failed.

## Knowledge Base and RAG

ChromaDB collection `historical_bug_reports` (~21,500 records from Eclipse, Mozilla, NetBeans, OpenOffice). Embedding model: all-MiniLM-L6-v2 (384-dim, normalized). Retrieval: `search_similar_bugs(query, top_k)` returns top-k by cosine similarity. No LLM generation. M4.2 adds Knowledge Base Growth (ingest curated resolved bugs).

## Defect Pattern Analytics

M4.1 Analytics module: `GET /analytics/overview`, `/distributions`, `/trends`. Computes counts, severity/priority/resolution distributions, component filters, themes from short_description, monthly/weekly trends.

## Implementation Details

- Backend: FastAPI with 26+ endpoints
- Frontend: Single-file `backend/static/index.html` (static HTML/JS/CSS)
- Storage: MongoDB (persistent) or in-memory fallback (when MONGODB_URL unset)
- Uploads: TXT/LOG/PY/JSON/PDF, max 5 MB, stored in `backend/uploads/`
- Agents: Deterministic heuristics, no LLM

## API Documentation

See `docs/M4_4_api_reference.md` and FastAPI auto-docs at `/docs`.

## Testing and Evaluation

- M2.4 Triage: severity 48.0%, priority 45.6%, component 48.0% (n=100, Stage B)
- M4.3 E2E: 11 tests passed, 79 regression passed
- M4.3 Duplicate (mock): TP=1, FP=0, TN=1, FN=0, P/R/F1=1.0 (mock-based, n=2)
- M4.3 Real duplicate (n=40): TP=0, FP=0, TN=20, FN=20, P=0.0, R=0.0, F1=0.0 (threshold unreachable)
- M4.3 RAG self-retrieval (n=30): HR@5=0.8667, HR@10=0.8667, MRR=0.7889
- M4.3 Agent timing: Triage 0.0358s, Log 0.0002s, Dup 0.0378s, RC 0.0954s, Rem 0.0851s, Orch 0.1258s (n=3)
- M4.2 KB integration: 8 new tests + 61 existing tests passed; real ChromaDB verified

## Results

System validation: CONDITIONAL PASS (smoke/structural level). Quantitative validation incomplete (mock duplicate metrics, self-retrieval only, no per-agent averaging).

## Limitations

1. No LLM/LangGraph/LangChain/React despite design docs.
2. Triage accuracy modest (48.0% severity, 45.6% priority, n=100).
3. Duplicate detection has 0% recall at default 0.85 threshold.
4. RAG hit-rate against independent labels not measured.
5. Uploaded files stored but not content-analyzed.
6. Knowledge Base UI form incomplete (no inputs, undefined handler).
7. Analytics UI partially implemented.
8. MongoDB optional — in-memory fallback loses data on restart.
9. Requirements unpinned.

## Future Scope

1. Lower duplicate detection threshold or add component-filtered retrieval.
2. Add LLM generation stage for richer diagnosis.
3. Implement React frontend or fix static UI.
4. Add labelled duplicate pairs for real precision/recall.
5. Add agent-level timing instrumentation.
6. Pin dependencies and add .env.example (done).
7. Implement file content analysis for uploads.

## Conclusion

BugSense demonstrates a working multi-agent bug diagnosis pipeline with semantic retrieval, deterministic analysis, and persistent storage. The system passes structural validation but has known quantitative and UI limitations that should be addressed before production use.

## References

- FastAPI: https://fastapi.tiangolo.com
- ChromaDB: https://docs.trychroma.com
- SentenceTransformers: https://www.sbert.net
- PyMongo: https://pymongo.readthedocs.io
- Eclipse/NetBeans/Mozilla/OpenOffice bug datasets