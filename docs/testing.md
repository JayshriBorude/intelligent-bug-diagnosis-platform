# M1.3 – Bug Submission Module Testing

## 1. MongoDB Persistence Testing

**Objective:**

To verify that submitted bug reports remain stored in MongoDB even after restarting the FastAPI backend server.

**Testing Procedure:**

1. Connected the FastAPI backend to MongoDB Atlas.
2. Submitted a sample bug report through the BugSense dashboard.
3. Verified that the submitted report was stored in the `bug_diagnosis_db` database, inside the `bug_reports` collection.
4. Stopped the FastAPI server.
5. Restarted the backend using Uvicorn.
6. Executed the GET `/bugs` API endpoint.
7. Verified that previously submitted bug reports were still available.

**Test Result:**

- MongoDB connection: Successful.
- Total bug reports retrieved: 4.
- Previously submitted reports: Available.
- Data persistence after server restart: Successful.

**Conclusion:**

MongoDB persistent storage is working successfully. Bug reports remain available even after restarting the backend server.

## 2. Technologies Used

- Python
- FastAPI
- Mon## 5. File Size Validation Testing

**Objective:** To verify that the system rejects uploaded files exceeding the maximum permitted size of 5 MB.

**Testing Procedure:**
1. Created a sample file of 6 MB.
2. Opened the FastAPI Swagger interface.
3. Submitted the file through the POST `/bugs` endpoint.
4. Observed the server response.

**Expected Result:**

HTTP 400 Bad Request

Error message: `File size must not exceed 5 MB.`

**Actual Result:** The backend rejected the oversized file.

**Status:** Passed.

## 6. Unsupported File Type Validation

**Objective:** To ensure that the system accepts only supported file extensions.

**Testing Procedure:**
1. Created a dummy `.exe` file.
2. Submitted it through the POST `/bugs` endpoint.
3. Checked the API response.

**Expected Result:**

HTTP 400 Bad Request

Error message: `Unsupported file type.`

**Actual Result:** The backend rejected the unsupported file.

**Status:** Passed.

## 7. Overall Testing Conclusion

The Bug Submission Module successfully passed the tested file upload, file type validation, file size validation, and MongoDB persistence tests.

The module supports TXT, LOG, PY, JSON, and PDF attachments with a maximum file size of 5 MB.goDB Atlas
- PyMongo
- Uvicorn

## 3. Outcome

The persistence test confirms that the Bug Submission Module can store and retrieve bug reports from MongoDB across backend server restarts.

---

## M4.3/M4.4 Testing Summary (Corrected)

### Test suites

| Suite | Tests | Result |
|---|---|---|
| test_e2e_pipeline.py | 11 | 11 passed |
| test_m43_evaluations.py | 4 | 4 passed |
| test_kb_agent_integration.py | 8 | 8 passed |
| test_root_cause_agent.py | 12 | 12 passed |
| test_remediation_agent.py | 11 | 11 passed |
| test_m2_5_duplicate_detection.py | 14 | 14 passed |
| test_orchestration.py | 16 | 16 passed |
| test_triage_agent.py | 17 | 17 passed |
| test_defect_analytics.py | 6 | 6 passed |
| test_knowledge_growth.py | 7 | 7 passed |
| test_m2_4_log_analysis_eval.py | 1 (10 cases) | 1 passed |

### Key metrics

- Duplicate (mock): TP=1, FP=0, TN=1, FN=0, P/R/F1=1.0 (n=2, mock-based)
- Duplicate (real, n=40): TP=0, FP=0, TN=20, FN=20, P=0.0, R=0.0, F1=0.0 (threshold unreachable at 0.85)
- RAG self-retrieval (n=30): HR@5=0.8667, HR@10=0.8667, MRR=0.7889
- Agent timing (n=3): Triage 0.0358s, Log 0.0002s, Dup 0.0378s, RC 0.0954s, Rem 0.0851s, Orch 0.1258s
- Triage (Stage B, n=100): severity 48.0%, priority 45.6%, component 48.0%

### Known limitations

- M4.3 conditional pass (smoke/structural level)
- Duplicate metrics mock-based only (real precision/recall not measured on labelled pairs)
- RAG hit-rate against independent labels not measured
- Per-agent timing single-run (n=3), no averaging over diverse inputs

## Test isolation and classification (Phase A/B/C)

`tests/conftest.py` guarantees hermetic execution under the default run:
`MONGODB_URL` is scrubbed to `""` at conftest import (before any backend
import loads `backend/.env`), `pymongo.MongoClient` is guarded to raise on
any connection attempt, ChromaDB retrieval runs against an in-memory
`FakeChromaCollection` in every importing namespace, `UPLOAD_DIR` is
redirected to per-test `tmp_path`, and agent/orchestration/knowledge state
is reset between tests.

Every test carries exactly one marker (registered in `pytest.ini`):

- `safe` (59) — fully isolated unit tests with mocked/fake boundaries.
- `integration` (61) — full-stack HTTP/orchestration tests on in-memory
  fakes and temporary resources only.
- `database` (10) — opt-in tests requiring real MongoDB/ChromaDB or actual
  persistent datasets (analytics CSV/Mongo reads, real-RAG hit rate,
  real-timing measurement, historical triage evaluations). Excluded from
  the default run and never run implicitly.

Commands:

```powershell
python -m pytest -q                                  # default: safe or integration (120 tests)
python -m pytest --collect-only -q -m database       # list the 10 opt-in database tests (do not run in CI)
python -m pytest -m database -q                      # explicit opt-in only, against real data
```
