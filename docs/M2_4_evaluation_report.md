# Milestone 2.4 Stage A — Baseline Evaluation Report

## 1. Scope and method
- Stage A only: baseline evaluation of existing agents. No agent logic was modified.
- Random seed: 42. Historical evaluation uses `data/processed/m2_4_eval_set.csv` (100 records, 25 per source project).
- Metrics implemented with the Python standard library (no new dependencies).
- Historical triage evaluation and synthetic log-analysis evaluation are reported separately.

## 2. Historical dataset summary
- Source: `data/processed/bugs_final.csv` (21,500 rows, 18 columns).
- Missing labels: severity 21, priority 1,661, component 0 (none missing, but 1,000 distinct values).
- Duplicate bug_ids: 0.
- Severity values: blocker, critical, enhancement, major, minor, normal, trivial.
- Priority values: P1–P5.
- Evaluation sample: 100 records (25 each: Eclipse, Mozilla, Netbeans, Openoffice).
- Valid denominators: severity 100, priority 90, component 100 (records excluded per metric only when that label is missing).

## 3. Triage Agent baseline metrics (n=100)
- Severity accuracy: 0.4500 (45/100)
- Priority accuracy: 0.4222 (38/90)
- Component exact-match: 0.4500 (45/100)
- Component normalized-match: 0.4800 (48/100)
- Mean severity confidence: 0.3265
- Mean priority confidence: 0.2960
- Severity misclassified: 55 (saved to `data/processed/m2_4_triage_misclassified.csv`)

Per-class (severity):
| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| Critical | 0.100 | 0.200 | 0.133 | 5 |
| High | 0.118 | 0.500 | 0.190 | 8 |
| Low | 0.000 | 0.000 | 0.000 | 15 |
| Medium | 0.755 | 0.556 | 0.640 | 72 |

Per-class (priority):
| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| P1 | 0.200 | 0.125 | 0.154 | 8 |
| P2 | 0.080 | 0.400 | 0.133 | 5 |
| P3 | 0.686 | 0.556 | 0.614 | 63 |
| P4 | 0.000 | 0.000 | 0.000 | 4 |
| P5 | 0.000 | 0.000 | 0.000 | 10 |

Confusion matrices are printed in the test output. Dominant misclassification: most non-Medium severities predicted as Medium; P3 dominates priority predictions.

## 4. Log Analysis Agent baseline metrics (10 curated cases)
- Format detection: 10/10 = 100.0%
- Exception type: 10/10 = 100.0%
- Error message: 9/10 = 90.0%
- Failure file: 10/10 = 100.0%
- Failure class: 10/10 = 100.0%
- Failure method: 10/10 = 100.0%
- Failure line: 10/10 = 100.0%
- Code path exact sequence: 10/10 = 100.0%
- Code path partial: 10/10 = 100.0%

Single mismatch: `incomplete` case — expected no error message, agent returned the frame line `"File \"x.py\", line 10, in foo"` as a message (over-extraction from unstructured input). All other fields matched exactly.

## 5. Common failure patterns
Triage:
- Class imbalance: dataset is dominated by "normal"/P3, and the rule-based agent defaults to Medium/P3, inflating Medium/P3 recall but starving Low/P4/P5.
- Severity keyword matching favors generic "error"/"high" keywords, mislabeling Critical/High cases as Medium.
- Component exact-match is low (0.45) partly because the agent's COMPONENT_HINTS map is case-sensitive-ish and the dataset uses mixed casing ("ui" vs "UI", "Releng" vs "RelEng"); normalized match only slightly better (0.48).
- ChromaDB similarity may skew predictions but is secondary to rule keywords.

Log analysis:
- Unstructured/incomplete inputs cause the agent to over-extract (e.g., treating a frame line as an error message).
- Non-canonical exception names (e.g., `IndexOutOfBoundsException`) are not classified (by design — no fabrication).
- No multi-log or real-world messy-log coverage in this baseline set.

## 6. Limitations
- Historical dataset has no stack traces/logs, so log-analysis evaluation relies on a small (10-case) synthetic set — not statistically significant.
- Component labels are noisy and inconsistently cased across projects.
- No per-class stratification beyond source project in the 100-record sample.
- Confidence is a heuristic extraction-completeness score, not a calibrated probability.

## 7. Recommended improvements for Stage B (not implemented)
- Add severity/priority keyword coverage for under-represented classes (Low, P4, P5) and rebalance rule strength.
- Normalize component casing in both agent and evaluation (case-insensitive lookup in `COMPONENT_HINTS`).
- Expand canonical exception map for commonly occurring non-canonical types where a clear canonical target exists.
- Refine unstructured-log message extraction to avoid treating frame lines as messages.
- Expand synthetic log test set to 50+ cases including real-world messy logs.
- Calibrate confidence against observed accuracy.

## 8. Files created
- `data/processed/m2_4_eval_set.csv` (100 records, seed 42)
- `data/processed/m2_4_triage_misclassified.csv` (55 rows)
- `tests/test_m2_4_triage_eval.py`
- `tests/test_m2_4_log_analysis_eval.py`
- `docs/M2_4_evaluation_report.md`

No agent, schema, orchestration, dataset, or embedding files were modified. All prior milestone tests remain green. Stage B not started.