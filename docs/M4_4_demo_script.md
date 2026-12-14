# M4.4 Demo Script — BugSense

## Pre-demo setup

1. Start backend: `python -m uvicorn backend.main:app --reload --reload-dir backend` from project root.
2. Ensure MongoDB connected (console shows "MongoDB connected successfully!").
3. Open browser: `http://127.0.0.1:8000/`
4. Open Swagger: `http://127.0.0.1:8000/docs`

## Demo sequence

### Step 1: Application overview (2 min)
- Show dashboard: Overview stats (Total Bugs, Critical, High, OrchDone).
- Show charts (severity distribution).
- Show navigation: Submit Bug, Diagnosis Report, Defect Analytics, Knowledge Base, Multi-Agent Status.

### Step 2: Submit a bug (3 min)
- Fill Submit Bug form with Database timeout scenario (see demo_bugs.json #1).
- Submit and show agent results (Triage, Log Analysis, Duplicate, Root Cause, Remediation).
- Note: file attachment is stored but not content-analyzed.

### Step 3: Diagnosis Report (2 min)
- Select a previously submitted bug from diagSelect.
- Show full diagnosis: Triage (severity/priority/component), Log Analysis (exception/file/line), Duplicate (candidates), Root Cause (hypotheses + evidence), Remediation (recommendations).

### Step 4: Historical evidence (1 min)
- Point out historical bug IDs in Root Cause supporting evidence and Duplicate candidates.
- Note similarity scores and that semantic similarity ≠ confirmed duplicate.

### Step 5: Knowledge Base Growth (3 min, via Swagger)
- POST /knowledge/validate with a resolved bug payload → show validation result.
- POST /knowledge/ingest → show ingestion success.
- POST /knowledge/ingest same bug_id → show "already_ingested" rejection.
- GET /knowledge/records → show ingested record.
- Note: ingested record's root_cause/resolution now contribute to Root Cause and Remediation agents.

### Step 6: Defect Analytics (1 min)
- Show Analytics dashboard: historical/submitted/combined totals.
- Note: full distributions/trends available via API.

### Step 7: API demonstration (2 min)
- Swagger: show /health, /bugs, /bug-context/{id}, /analytics/overview, /knowledge/records.
- Show 26 endpoints across 9 router tags.

### Step 8: Testing results (2 min)
- Present M4.3 evaluation: 11 E2E passed, 79 regression passed, 6 analytics, 7 knowledge.
- Present duplicate metrics (mock-based, P/R/F1=1.0, n=2).
- Present RAG self-retrieval (HR@5=0.8667, MRR=0.7889).
- Present agent timing table.
- Disclose: conditional pass, threshold unreachable, no real duplicate labels.

### Fallback notes
- If MongoDB unavailable: system uses in-memory fallback (data lost on restart). Set MONGODB_URL in backend/.env.
- If ChromaDB slow: first retrieval ~10s (model loading). Subsequent queries ~0.04s.
- Knowledge Base UI form is incomplete — use Swagger for KB demo.

## Demo bugs

See `docs/demo/demo_bugs.json` for 5 prepared payloads.