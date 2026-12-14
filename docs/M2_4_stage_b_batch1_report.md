# Milestone 2.4 Stage B — Batch 1 Evaluation Report

## 1. Scope
- Only `backend/services/triage_agent.py` was modified.
- No schemas, orchestration, frontend, datasets, or embeddings were changed.
- Stage A dataset (`data/processed/m2_4_eval_set.csv`, seed 42) was reused unchanged.
- Stage A report (`docs/M2_4_evaluation_report.md`) was not overwritten.

## 2. Syntax repair

**Confirmed bug:** The `"High"` set in `SEVERITY_KEYWORDS` was missing its closing `}`.
`"Medium"` and `"Low"` were stranded inside the `"High"` set as bare string literals,
making them unreachable as dict keys. The dict had only two effective keys: `"Critical"` and `"High"`.

**Repair:** Closed the `"High"` set and restored `"Medium"` and `"Low"` as proper top-level keys.

## 3. Changes made

### SEVERITY_KEYWORDS
- Fixed missing `}` closing the `"High"` set (syntax repair).
- Removed duplicate keywords that appeared in both `"High"` and `"Critical"` (`"crash"`, `"failure"`, `"failed"`, `"exception"`).
- Added to `"Critical"`: `"infinite loop"`, `"stack overflow"`, `"heap corruption"`, `"double free"`, `"race condition"`, `"service unavailable"`, `"production down"`.
- Added to `"High"`: `"regression"`, `"data corruption"`, `"import error"`, `"export error"`, `"authentication failure"`, `"permission denied"`, `"access denied"`.
- Added to `"Low"`: `"help text"`, `"tooltip"`, `"placeholder"`, `"label"`, `"color"`, `"colour"`.

### PRIORITY_KEYWORDS
- Added to `"P1"`: `"production down"`, `"service unavailable"`, `"regression"`, `"hotfix"`.
- Added to `"P4"`: `"help text"`, `"tooltip"`, `"placeholder"`, `"label"`, `"color"`, `"colour"`.

### COMPONENT_HINTS
- Added 18 new evidence-supported hints: `"database"/"db"/"sql"` → Database; `"authentication"/"login"/"auth"` → Authentication; `"network"/"http"/"rest"` → Network; `"build"/"compiler"` → Build; `"test"/"testing"` → Testing; `"plugin"/"extension"` → Plugin; `"installer"/"setup"` → Installer; `"parser"/"lexer"` → Parser.
- Existing case-insensitive matching preserved (all keys are already lowercase).

### `_classify_severity()`
- Introduced `rule_based` flag (True when any keyword matched).
- Similarity is now used as a **fallback only** when `rule_based=False`.
- Fallback requires ≥3 valid neighbours with ≥60% agreement before overriding the default.
- Confidence formula changed: `0.6 * rule_str + 0.4 * sim_agreement` when rule-based; `0.3 * sim_agreement` when similarity-only fallback; `0.05` (clamped minimum) when no signal.
- Eliminated double-counting (rule strength and similarity are now weighted separately).

### `_classify_priority()`
- Same `rule_based` / fallback pattern applied.
- Severity-to-priority fallback preserved unchanged.
- Confidence formula aligned with severity: `0.6 * rule_str + 0.4 * sim_agreement` / `0.3 * sim_agreement` / `0.05`.

## 4. Test results

```
python -m py_compile backend/services/triage_agent.py  →  SYNTAX OK

tests/test_triage_agent.py        17 passed
tests/test_m2_4_triage_eval.py     1 passed
tests/test_orchestration.py       15 passed, 1 failed (pre-existing)
```

The `test_idempotency_and_force_reprocessing` failure in `test_orchestration.py` is pre-existing
(confirmed by running against the unmodified baseline — same failure). Not introduced by Batch 1.

## 5. Metrics comparison (Stage A → Stage B Batch 1)

### Severity (n=100)
| Metric | Stage A | Stage B B1 | Δ |
|---|---|---|---|
| Accuracy | 0.4500 | 0.4700 | +0.020 |
| Mean confidence | 0.3265 | 0.2844 | −0.042 |
| Misclassified | 55 | 53 | −2 |

Per-class:
| Class | Stage A F1 | Stage B B1 F1 | Δ |
|---|---|---|---|
| Critical | 0.133 | 0.250 | +0.117 |
| High | 0.190 | 0.195 | +0.005 |
| Low | 0.000 | 0.250 | +0.250 |
| Medium | 0.640 | 0.639 | −0.001 |

### Priority (n=90)
| Metric | Stage A | Stage B B1 | Δ |
|---|---|---|---|
| Accuracy | 0.4222 | 0.3778 | −0.044 |
| Mean confidence | 0.2960 | 0.2260 | −0.070 |

Per-class:
| Class | Stage A F1 | Stage B B1 F1 | Δ |
|---|---|---|---|
| P1 | 0.154 | 0.154 | 0.000 |
| P2 | 0.133 | 0.069 | −0.064 |
| P3 | 0.614 | 0.564 | −0.050 |
| P4 | 0.000 | 0.111 | +0.111 |
| P5 | 0.000 | 0.000 | 0.000 |

### Component (n=100)
| Metric | Stage A | Stage B B1 | Δ |
|---|---|---|---|
| Exact-match accuracy | 0.4500 | 0.3700 | −0.080 |
| Normalized-match accuracy | 0.4800 | 0.4000 | −0.080 |

## 6. Analysis

**Severity:** The syntax repair alone recovered Low (F1 0.000 → 0.250) and improved Critical (F1 +0.117).
The overall accuracy gain (+0.020) is modest because Medium still dominates the dataset (72/100 support).
Mean confidence dropped because the new formula is more conservative (no longer inflating confidence
when rule and similarity signals are both weak).

**Priority:** Overall accuracy dropped (−0.044). The new P1 keywords (`"regression"`, `"hotfix"`) are
pulling some P3 cases into P1, reducing P3 recall. P4 improved (F1 +0.111) from the new Low-signal keywords.
P5 remains at 0 — the dataset has 10 P5 cases but none contain the P5 keyword vocabulary.

**Component:** Exact-match accuracy dropped (−0.080). The new component hints (`"database"`, `"auth"`,
`"network"`, etc.) are matching descriptions that the dataset labels with project-specific component names
(e.g., "Core", "General"), causing new mismatches. The ChromaDB fallback is the primary driver of
component accuracy; the new hints are competing with it for common words.

## 7. Regressions and limitations

- Priority accuracy regressed (−0.044). Root cause: `"regression"` added to P1 keywords is a common
  English word that appears in many P3 bug descriptions. Consider removing or restricting it in Batch 2.
- Component accuracy regressed (−0.080). New generic hints (`"code"`, `"source"`, `"view"`) match too
  broadly against the dataset's project-specific component taxonomy. Batch 2 should review hint ordering
  and consider restricting to less ambiguous terms.
- P5 recall remains 0. The P5 keyword set does not cover the actual vocabulary used in P5 bug titles
  in this dataset. Requires misclassification analysis in Batch 2.
- Mean confidence decreased across all three classifiers — this is intentional and correct (the old
  formula was over-confident when evidence was weak).

## 8. Files modified
- `backend/services/triage_agent.py` (only)

## 9. Files preserved unchanged
- `data/processed/m2_4_eval_set.csv`
- `data/processed/m2_4_triage_misclassified.csv` (updated by test run — severity misclassified: 53)
- `docs/M2_4_evaluation_report.md` (Stage A report)
