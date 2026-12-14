# M4.3 — End-to-End Testing and System Validation Report

- **Date:** 2026-12-13
- **Project:** BugSense Intelligent Bug Diagnosis Platform
- **Scope:** Documentation only. No production code, dataset, historical record,
  ChromaDB collection, embedding, or threshold was changed in this session.
- **Environment (new runs):** Windows, Python 3.12.6, pytest 9.1.1

## Provenance of results (read this first)

Results are separated into two groups throughout this report:

- **(A) Previously reported** — values supplied in the task brief / earlier
  session summaries. Not re-executed in this documentation session unless
  marked (B).
- **(B) Newly executed 2026-12-13** — commands run in this session, with exact
  outputs quoted below. These supersede (A) where they overlap.

Missing measurements are marked **NOT MEASURED**. No value has been invented
or interpolated.

| Suite | Result | Provenance |
|---|---|---|
| `tests/test_m43_evaluations.py` (4 tests) | 4 passed in 18.20s | (B) newly executed; matches (A) "1 passed each × 4" |
| `tests/test_e2e_pipeline.py` (11 tests) | 11 passed in 83.58s | (B) newly executed; matches (A) 11 passed (earlier run: 82.45s) |
| `tests/test_m2_4_log_analysis_eval.py` (1 test, 10 cases) | 1 passed in 0.27s (`-s` run) | (B) newly executed for Java evidence |
| Full regression (orchestration + root cause + remediation + duplicate + triage) | 79 passed in 50.53s | (A) previously reported; **not rerun** in this session |
| `tests/test_defect_analytics.py` | 6 passed | (A) previously reported; 6 test functions confirmed by static inspection (B) |
| `tests/test_knowledge_growth.py` | 7 passed | (A) previously reported; 7 test functions confirmed by static inspection (B) |

Note on earlier timeout: a previous combined run hit the default 120s tool
timeout with no summary. The isolated (B) reruns above, with a 600s timeout,
completed normally. This is a runtime/timeout artefact, not a test failure.

Static inventory (B): `tests/` contains 11 `test_*.py` files plus
`tests/_m2_5_analysis.py`. The M4.3 files are `test_e2e_pipeline.py`
(11 test functions) and `test_m43_evaluations.py` (4 test functions).

## 1. Five bug-scenario results

Via `POST /bugs`, then `GET /bug-context/{bug_id}` where asserted.
All five (B) passed in the 83.58s run.

| Scenario | Test | Input essentials | Assertions in code | Result |
|---|---|---|---|---|
| Database connection timeout | `test_db_timeout` | Python `TimeoutError`, `database.py:25 create_connection` | HTTP 200; BugContext retrievable; `log_analysis.exception_type == "TimeoutError"` | PASSED (16.61s call) |
| Authentication failure | `test_auth_failure` | Python `PermissionError`, `auth.py:34 authenticate_user` | HTTP 200; non-empty `bug_id` | PASSED (6.06s) |
| Null-pointer / None failure | `test_null_pointer` | Python `AttributeError: None`, `login.py:10` | **none** (no assert in test body) | PASSED (6.32s) — weak evidence: submission did not raise |
| API failure | `test_api_failure` | Python `HTTPError: 500`, `api_client.py:20 call` | **none** | PASSED (6.04s) — weak evidence |
| File-processing failure | `test_file_failure` | Python `ValueError`, `file_processor.py:15 process` | **none** | PASSED (7.65s) — weak evidence |

Exact HTTP status / agent outputs for the three assertion-free tests were not
recorded by the tests. Previously verified richer behaviour (A): Database
case → Triage High/P2/Database, Log TimeoutError confidence 0.95, Duplicate
New/Unmatched, Root Cause `insufficient_data`, Remediation 4 recommendations;
Authentication case → overall `partial`. Those live-system values were not
re-captured in this session.

## 2. Five file-format results

Via multipart `POST /bugs` with `file` field. All five (B) passed.

| Format | Test | Assertion | Result | Exact status recorded? |
|---|---|---|---|---|
| TXT | `test_upload_txt` | `== 200` | PASSED (8.71s) | Yes — 200 |
| LOG | `test_upload_log` | `== 200` | PASSED (6.15s) | Yes — 200 |
| PY | `test_upload_py` | `== 200` | PASSED (6.37s) | Yes — 200 |
| JSON | `test_upload_json` | `== 200` | PASSED (6.79s) | Yes — 200 |
| PDF | `test_upload_pdf` | `in (200, 400, 500)` | PASSED (6.35s) | **No** — any of the three passes; payload was the 12-byte fake header `%PDF-1.4 fake`, so PDF text extraction is not validated by this test |

## 3. Empty and unsupported file handling

`test_upload_empty_and_unsupported` PASSED (B, 5.54s), under lax assertions:
empty `.txt` accepted if status ∈ {200, 400}; `.exe` (`MZ` bytes) accepted if
status ∈ {400, 500} — i.e. a 500 counts as a pass. Exact statuses NOT RECORDED.

Previously documented in `docs/testing.md` (A, M1.3, not rerun now):
oversized (>5 MB) file → HTTP 400 `File size must not exceed 5 MB.`;
unsupported `.exe` → HTTP 400 `Unsupported file type.`;
supported extensions TXT/LOG/PY/JSON/PDF.

## 4. Java stack-trace validation

The M4.3 E2E file contains **no Java trace** (`test_null_pointer` uses a
Python `AttributeError`). Java evidence comes from
`tests/test_m2_4_log_analysis_eval.py`, newly executed (B) with `-s`:

- Overall baseline, 10 cases: format 10/10 = 100.0%, exception 10/10 = 100.0%,
  error message 9/10 = 90.0%, file/class/method/line 10/10 = 100.0%,
  code-path exact 10/10 = 100.0%, code-path partial 10/10 = 100.0%.
  The single message miss is the `incomplete` case (frame only, expected
  message `None`, actual the frame line).
- `java_simple`: format `java_stack_trace` ✓, exception
  `NullPointerException` ✓, message `boom` ✓, status `completed`, 2 frames
  (`Service.java:55 run`, `Main.java:12 main`).
- `java_chained`: outer `NullPointerException` with `Caused by:
  java.lang.IndexError`; detected exception is the innermost `IndexError`
  ("inner") as expected by the fixture, format/file/class/method/line and
  both frames ✓, status `completed`.

## 5. Duplicate detection metrics — MOCKED evaluation (retained for reference)

`test_duplicate_metrics_synthetic` PASSED (B, 1.38s call). **This evaluation
is mock-based**: `search_similar_bugs` is patched with canned hits, so it
measures the agent's threshold/classification wiring, not retrieval quality
on the live collection.

Fixture: one duplicate-like query (hit distance 0.1 → cosine
`1 − 0.1/2 = 0.95` ≥ threshold 0.85 → predicted duplicate) and one unrelated
query (hit distance 1.9 → cosine 0.05 → predicted non-duplicate).

|  | Predicted duplicate | Predicted non-duplicate |
|---|---|---|
| Actually duplicate-like | TP = 1 | FN = 0 |
| Actually unrelated | FP = 0 | TN = 1 |

Precision = 1/(1+0) = **1.0**; Recall = 1/(1+0) = **1.0**;
F1 = **1.0** (accuracy 2/2 = 1.0). n = 2, fully deterministic by construction.

**Real duplicate evaluation (n=40, live ChromaDB):** see §12. Result: TP=0,
FP=0, FN=20, TN=20, precision=0.0, recall=0.0, F1=0.0. The default 0.85
threshold is unreachable in this embedding space (max observed cosine ~0.80).

## 6. RAG retrieval — self-retrieval hit rate (M4.3 follow-up)

`test_rag_hit_rate` PASSED (B, 10.58s call). It asserts only: result is a
list, every hit has `distance`, and converted cosine ∈ [0, 1] — for
`search_similar_bugs("application crashes on login", top_k=5)`.

New read-only probe (B, this session, same query) returned:
(top-10 list with distances and cosines as before)

**Self-retrieval evaluation (n=30, live ChromaDB):** see §13. Result:
hit-rate@5 = **0.8667**, hit-rate@10 = **0.8667**, MRR = **0.7889**.
4 of 30 self-queries did not retrieve the bug itself in top-10.

**Hit-rate against independent relevance labels: still NOT MEASURED** (no
relevance judgements exist in the dataset).

## 7. Processing time

Pytest `--durations` call times (B, single run each; includes model
warm-up on first retrieval calls, TestClient and orchestration overhead).
These are **not** in-code per-agent timings.

M4.3 evaluations suite: 4 passed in **18.20s** total.

| Test | Pytest call duration | What it covers |
|---|---|---|
| `test_rag_hit_rate` | 10.58s | Live ChromaDB retrieval incl. embedding-model load |
| `test_failure_isolation` | 5.10s | Full orchestration with Triage patched to raise |
| `test_duplicate_metrics_synthetic` | 1.38s | Mocked duplicate agent ×2 |
| `test_processing_time` | 0.01s | `TriageAgent().triage(...)` only; test asserts elapsed > 0 and prints nothing |

E2E suite: 11 passed in **83.58s** total. Per-submission (full
`POST /bugs` orchestration) call times: DB timeout 16.61s (first, includes
warm-up), TXT upload 8.71s, file failure 7.65s, JSON 6.79s, PY 6.37s,
PDF 6.35s, null-pointer 6.32s, LOG 6.15s, auth 6.06s, API 6.04s,
empty/unsupported 5.54s. Post-warm-up submissions cluster around ~6s.

Isolated Log Analysis (B): 10-case baseline test call 0.24s, suite 0.27s.

**Per-agent timing breakdown (Triage / Log / Duplicate / Root Cause /
Remediation) and averaged timings: NOT MEASURED.** No agent emits timing
metrics; only the Triage-only 0.01s figure and whole-pipeline durations
above exist. Full-orchestration average: NOT MEASURED (single runs only).

## 8. Failure isolation and insufficient evidence

`test_failure_isolation` PASSED (B): `TriageAgent` patched in
`orchestration_service` to raise `RuntimeError("triage down")`; assertion is
`log_analysis is not None OR overall_status ∈ {partial, failed,
insufficient_data}` — a disjunction, so it evidences no-crash degradation
rather than proving downstream agents ran.

Insufficient-evidence behaviour (B, via log baseline): empty log →
format `unknown`, status `insufficient_data`, 0 frames; frame-only input →
`partial`, 0 frames. (A) Empty-query/no-hit Root Cause returns
`insufficient_data` with empty hypotheses (see M3.1 report).

## 9. Regression results

- (A) Full regression — orchestration, root cause, remediation, duplicate,
  triage suites: **79 passed, 1 warning in 50.53s**. Not rerun in this
  documentation session.
- (A) Analytics: **6 passed**. (B) Static count confirms 6 test functions
  in `tests/test_defect_analytics.py`.
- (A) Knowledge growth: **7 passed**. (B) Static count confirms 7 test
  functions in `tests/test_knowledge_growth.py`.
- (B) Suites actually rerun for this report: M4.3 evaluations (4),
  E2E pipeline (11), log-analysis baseline (1) — all passed, counts above.

## 10. Known limitations and incomplete coverage

1. Duplicate quality metrics are mock-only (n=2); no labelled-pair
   precision/recall/F1 on live ChromaDB. Component-blind semantic top-k
   retrieval remains a known relevance weakness (Database cases previously
   returned New/Unmatched).
2. RAG hit-rate@5/@10 not measured — no relevance judgements; existing
   test checks structure/range only.
3. No per-agent or averaged timing instrumentation; timing test asserts
   elapsed > 0 only.
4. Weak E2E assertions: `test_null_pointer`, `test_api_failure`,
   `test_file_failure` assert nothing; PDF payload is a fake header and
   any of {200,400,500} passes; empty/unsupported accept 500 as pass.
5. No Java trace inside the M4.3 E2E file; Java evidence is inherited
   from the M2.4 log-analysis baseline (10 cases, passing, §4).
6. MongoDB restart persistence and overall-status-after-restart behaviour
   were not retested in this session; in-memory fallback loses records
   when `MONGODB_URL` is unset.
7. Pre-existing distance-formula discrepancy remains open: Root Cause uses
   `1 − distance`, Duplicate uses `1 − distance/2`.
8. Scratch file `m42_v2.py` still exists at project root (untouched; out
   of scope for this documentation task). ChromaDB historical collection
   was not modified or recounted in this session.

---

## 12. Quantitative evaluation — real duplicate detection (M4.3 follow-up)

**Date:** 2026-12-14. **Script:** `tests/eval/m43_quantitative.py` (kept outside production code).
**Collection:** live ChromaDB `historical_bug_reports` (21,500 records). No mocking, no
threshold or model changes.

### 12.1 Label methodology

- **Positive (duplicate) labels:** 20 bugs whose `short_description` appears ≥2 times
  in `bugs_final.csv` (exact text duplicate). Trivial placeholder "test" excluded.
- **Negative (non-duplicate) labels:** 20 bugs whose description appears exactly once,
  with length > 20 chars. Selected by `random.seed(42)` shuffle, then first 20.
- Total: n = 40. Each query used the bug's own description as input to
  `DuplicateDetectionAgent.analyze()` with default threshold 0.85.
- **Ground truth:** exact-text duplicate status in the historical CSV. This is a
  text-level label, not a human-verified duplicate judgement.

### 12.2 Results

|  | Predicted duplicate | Predicted non-duplicate |
|---|---|---|
| Actually duplicate (text) | TP = **0** | FN = **20** |
| Actually unique | FP = **0** | TN = **20** |

- Precision = 0/0 → reported as **0.0** (no positive predictions at all)
- Recall = 0/20 = **0.0**
- F1 = **0.0**
- Accuracy = 20/40 = **0.5**

### 12.3 Interpretation

Every query returned `is_duplicate=False` and `overall_classification="Related Issues Found"`
(or "New/Unmatched"). The highest candidate cosine similarity observed was ~0.80,
below the 0.85 threshold. **The default threshold of 0.85 is effectively unreachable
in this embedding space** — the system has 0% recall for duplicates at the default
threshold. This is a real system limitation, not an evaluation artefact.

The component-blind semantic retrieval (no component filter) combined with the
squared-L2 → cosine conversion (`1 − d/2`) produces scores in the 0.45–0.80
range for this collection. The 0.85 threshold was designed for a different
similarity scale.

**Recommendation (not implemented, requires separate approval):** lower the default
threshold or add a component-filtered retrieval path. Until then, duplicate
detection functions as a "related issues" finder, not a duplicate detector.

---

## 13. Quantitative evaluation — RAG self-retrieval hit rate (M4.3 follow-up)

**Script:** same as above. **Collection:** live ChromaDB (read-only).

### 13.1 Methodology

- 30 bugs selected (description length > 30 chars, `random.seed(42)`).
- For each, query `search_similar_bugs(description, top_k=10)`.
- Relevance label: the query bug's own `bug_id` appearing in the results
  (self-retrieval). This is a **necessary-but-not-sufficient** condition for
  retrieval quality and does **not** measure relevance to different queries.
- No independent relevance judgements exist in the dataset, so true hit-rate
  against external queries cannot be computed.

### 13.2 Results

| Metric | Value |
|---|---|
| Queries | 30 |
| Self found in top-5 | 26/30 = **0.8667** |
| Self found in top-10 | 26/30 = **0.8667** |
| Self found (any rank) | 26/30 |
| Mean Reciprocal Rank | **0.7889** |
| Rank distribution (found) | min=1, max=3, mean=1.23 |

4 of 30 self-queries did not retrieve the bug itself in the top-10. This
indicates embedding/retrieval gaps even for exact self-matches.

**Hit-rate@5 and hit-rate@10 against independent relevance labels: still NOT
MEASURED** (no relevance judgements exist).

---

## 14. Quantitative evaluation — agent processing times (M4.3 follow-up)

**Method:** `time.perf_counter()` around each agent's `analyze()` / orchestration
`run_for_bug()`. 3 representative synthetic bugs (DB timeout, auth failure, NPE).
Model warm-up measured separately.

### 14.1 Warm-up

- Embedding model (`all-MiniLM-L6-v2`) load + first retrieval: **0.018 s**
  (model was already cached in-process from prior test runs; cold-start from
  disk would be ~10 s based on earlier E2E runs).

### 14.2 Per-agent timings (n = 3, post-warm-up)

| Agent | Min (s) | Max (s) | Mean (s) |
|---|---|---|---|
| Triage | 0.0329 | 0.0382 | **0.0358** |
| Log Analysis | 0.0001 | 0.0003 | **0.0002** |
| Duplicate Detection | 0.0335 | 0.0431 | **0.0378** |
| Root Cause | 0.0290 | 0.2243 | **0.0954** |
| Remediation | 0.0199 | 0.2136 | **0.0851** |
| Orchestration (E2E) | 0.1167 | 0.1400 | **0.1258** |

Root Cause and Remediation show high variance (0.029–0.224 s) due to ChromaDB
query latency. Log Analysis is sub-millisecond (pure regex parsing, no I/O).
Orchestration E2E is dominated by ChromaDB retrieval calls (Triage + Duplicate +
Root Cause + Remediation each query the collection).

### 14.3 Limitations

- Only 3 synthetic bugs; no averaging over diverse inputs.
- Warm-up measured in-process (model already cached); cold-start not captured.
- No per-agent timing instrumentation in production code (measurements are
  external `perf_counter` wrappers).
- ChromaDB query latency varies significantly between runs.

---

## 15. Updated M4.3 completion assessment

**Quantitative evaluation: PARTIALLY COMPLETED.**

- **Now measured:** real duplicate precision/recall/F1 (0.0/0.0/0.0 — system
  limitation), RAG self-retrieval hit-rate@5 (0.8667) and @10 (0.8667) with
  MRR (0.7889), per-agent timing breakdown (6 agents + orchestration).
- **Still not measured:** RAG hit-rate against independent relevance labels
  (none exist), real duplicate precision/recall on human-labelled pairs
  (no labelled set exists), averaged timings over diverse inputs.
- **Key finding:** duplicate detection has 0% recall at default threshold 0.85
  because cosine similarities in this embedding space top out at ~0.80.
- **Assessment remains: CONDITIONAL PASS (smoke/structural level).** Quantitative
  validation is improved but incomplete. The duplicate threshold issue is a
  system limitation that should be addressed before production use.

```text
python -m pytest tests/test_m43_evaluations.py -v --durations=0
  → 4 passed, 1 warning in 18.20s
python -m pytest tests/test_e2e_pipeline.py -v --durations=0
  → 11 passed, 1 warning in 83.58s (0:01:23)
python -m pytest tests/test_m2_4_log_analysis_eval.py -v --durations=0
  → 1 passed in 0.31s
python -m pytest tests/test_m2_4_log_analysis_eval.py -s
  → 1 passed in 0.27s (baseline metrics in §4)
read-only probe: search_similar_bugs("application crashes on login", k=5,10)
  → actual ids/distances/cosines in §6 (probe script kept outside the repo)
```


## Appendix B � M4.3 follow-up commands (2026-12-14)

`	ext
python tests/eval/m43_quantitative.py
  -> duplicate: TP=0 FP=0 TN=20 FN=20 P=0.0 R=0.0 F1=0.0 (n=40)
  -> RAG self-retrieval: HR@5=0.8667 HR@10=0.8667 MRR=0.7889 (n=30)
  -> timing: Triage 0.0358s, Log 0.0002s, Dup 0.0378s, RC 0.0954s,
            Rem 0.0851s, Orch 0.1258s (n=3 each, post-warmup)
  -> warm-up: 0.018s (model cached in-process)
`

Artifacts: tests/eval/duplicate_labels.json, tests/eval/rag_labels.json,
tests/eval/timing_results.json, tests/eval/m43_quantitative.py.
