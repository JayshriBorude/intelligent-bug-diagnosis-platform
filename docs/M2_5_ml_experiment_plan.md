# Milestone 2.5 — ML Experiment Plan: Accuracy Optimization

## 1. Objective

Improve triage classification accuracy from the Batch 2 rule-based baseline toward the 80% target:

| Task | Batch 2 Baseline | Target |
|---|---|---|
| Severity accuracy | 48.00% | ≥ 80% |
| Priority accuracy | 45.56% | ≥ 80% |
| Component exact-match | 48.00% | ≥ 80% |

This document covers dataset inspection, split strategy, model comparison plan, leakage prevention, and evaluation criteria. No agent, schema, orchestration, frontend, or dataset file is modified here.

---

## 2. Dataset Inspection

All figures below are from running `tests/_m2_5_analysis.py` against `data/processed/bugs_final.csv`.

### 2.1 Basic Properties

| Property | Value |
|---|---|
| Total rows | 21,500 |
| Columns | 18 (bug_id, short_description, classification, product, component, rp, os, status, resolution, priority, severity, source_project, created_date, updated_date, re, at, severity_original, priority_original) |
| Feature used for classification | `short_description` (mean 60.4 chars, max 200 chars) |
| Source projects | Eclipse (8,477), OpenOffice (4,553), Netbeans (4,305), Mozilla (4,165) |

### 2.2 Missing Values

| Column | Missing |
|---|---|
| severity | 21 rows (blank string, not NaN) |
| priority | 1,661 rows (blank string) |
| component | 0 |
| short_description | 0 |

The 21 severity-blank rows and 1,661 priority-blank rows are excluded from their respective tasks only. They are not dropped from the dataset globally.

### 2.3 Severity Class Distribution (after label mapping)

Raw labels (`normal`, `enhancement`, `major`, `minor`, `critical`, `blocker`, `trivial`) are mapped to four canonical classes via `SEVERITY_LABEL_MAP`.

| Mapped Class | Count | Share |
|---|---|---|
| Medium | 16,783 | 78.1% |
| Low | 2,681 | 12.5% |
| High | 1,163 | 5.4% |
| Critical | 852 | 4.0% |
| Unmapped / excluded | 21 | 0.1% |
| **Total usable** | **21,479** | |

Medium dominates at 78%. This is the primary driver of the rule-based agent defaulting to Medium and achieving only 48% accuracy — it is essentially a majority-class baseline.

### 2.4 Priority Class Distribution (valid P1–P5 only)

| Class | Count | Share |
|---|---|---|
| P3 | 14,860 | 74.9% |
| P5 | 2,174 | 11.0% |
| P2 | 1,104 | 5.6% |
| P1 | 1,046 | 5.3% |
| P4 | 655 | 3.3% |
| Missing / invalid | 1,661 | excluded |
| **Total usable** | **19,839** | |

P3 dominates at 75%. The rule-based agent's 45.56% accuracy is close to the P3 majority-class baseline (~75% recall on P3 but near-zero on all others).

### 2.5 Component Class Distribution

- Distinct component labels in full dataset: **1,000**
- Top components: UI (1,178), Core (1,176), ui (858), General (737), editing (722), code (582), open-import (434), CI-Jenkins (401)
- The eval set contains **62 distinct component labels**, of which only **26** are covered by `COMPONENT_HINTS`
- Case inconsistency is widespread: `UI` vs `ui`, `Core` vs `core`, `Code` vs `code`, `editing` vs `Editing`

Component is a **multi-class problem with 1,000 classes**, most of which have very few examples. The top 40 components cover the majority of records; the long tail (960+ components) is sparse. This makes 80% exact-match accuracy structurally very difficult without restricting to top-N classes or using normalized matching.

### 2.6 Duplicate Records

- Exact duplicate `short_description` strings: **923 out of 21,500 (4.3%)**
- Eval set descriptions found verbatim in the full dataset: **511 out of 100 eval records** (i.e., 511 full-dataset rows share a description with an eval record)

This confirms that naive random splitting would leak near-identical descriptions across train and test, inflating test accuracy. Deduplication-aware splitting is required.

### 2.7 Root Cause of Baseline Failures (from analysis)

**Severity:**
- 24 of 52 errors are Medium→High: generic keywords (`error`, `exception`, `issue`, `bug`, `problem`) fire on Medium bugs and push them to High
- 12 of 52 errors are Low misclassifications: Low bugs have no matching Low keywords, so they fall through to Medium or High via other keyword matches
- 3 Critical bugs are missed entirely because their descriptions contain no Critical keywords

**Priority:**
- 83 of 90 priority eval cases produce rule errors
- 57 P3 cases fall through to FALLBACK (no keyword fires at all)
- The rule-based system is essentially a keyword lookup that fails on the 75% of bugs that use neutral, technical language

---

## 3. Split Strategy

### 3.1 Rationale

Three constraints must be satisfied simultaneously:
1. **No description leakage**: identical or near-identical descriptions must not appear in both train and test
2. **Stratification**: class proportions must be preserved across splits, especially for minority classes (Critical n=852, P4 n=655)
3. **Locked test set**: the existing `data/processed/m2_4_eval_set.csv` (100 records, seed 42) is the locked test set and must not be used for training or validation

### 3.2 Proposed Split

```
Full dataset (21,500 rows)
│
├── Locked test set: m2_4_eval_set.csv (100 rows, already fixed)
│   └── These 100 bug_ids are excluded from all training and validation
│
├── Deduplication step:
│   ├── Identify all rows whose short_description matches any eval set description
│   │   (511 rows found in full dataset)
│   └── Remove these 511 rows from the training pool entirely
│
└── Remaining pool (~20,889 rows after removing eval matches)
    ├── Training set: 70% stratified by label → ~14,622 rows
    ├── Validation set: 15% stratified by label → ~3,133 rows
    └── (Test = locked m2_4_eval_set.csv, 100 rows)
```

**Stratification key**: For severity, stratify on `sev_mapped`. For priority, stratify on `priority` (P1–P5 only). For component, stratify on component label but only for the top-N classes (see Section 5.3).

**Implementation note**: Use `sklearn.model_selection.train_test_split` with `stratify=` parameter. Fit all vectorizers and preprocessors on the training set only. Apply the fitted objects to validation and test sets.

### 3.3 Why Not Group-Based Splitting

Group-based splitting (e.g., by `source_project`) would ensure cross-project generalization but would reduce training data significantly and make the 80% target harder to assess fairly. Since the locked eval set already samples 25 records per project (stratified by source), the stratified random split with deduplication is the appropriate choice for this experiment.

---

## 4. Model Comparison Plan

Three systems will be compared for each of the three tasks (severity, priority, component):

| System | Description |
|---|---|
| **Baseline** | Current rule-based agent (Batch 2 results from `m2_4_eval_set.csv`) |
| **TF-IDF + LR** | TF-IDF vectorizer + Logistic Regression (L2, `max_iter=1000`) |
| **TF-IDF + SVM** | TF-IDF vectorizer + Linear SVM (`LinearSVC`, `max_iter=2000`) |

### 4.1 Feature Engineering

Input: `short_description` (single text field, mean 60 chars).

TF-IDF configuration to evaluate:
- `ngram_range`: (1,1) vs (1,2) — unigrams vs unigrams+bigrams
- `max_features`: 10,000 / 20,000 / 50,000
- `sublinear_tf`: True (log normalization, standard for short text)
- `min_df`: 2 (remove hapax legomena)
- `analyzer`: `word`

All vectorizer parameters are fitted on the training set only.

### 4.2 Class Imbalance Handling

Both severity and priority are severely imbalanced (Medium 78%, P3 75%). Two strategies will be compared:

- **`class_weight='balanced'`**: automatically reweights classes inversely proportional to frequency. Available in both `LogisticRegression` and `LinearSVC`.
- **No reweighting**: baseline comparison to measure the effect of reweighting.

For component, the top-N class restriction (see Section 5.3) reduces the imbalance problem.

### 4.3 Hyperparameter Search

A small grid search on the validation set:

| Parameter | Values |
|---|---|
| `C` (LR / SVM regularization) | 0.1, 1.0, 10.0 |
| `ngram_range` | (1,1), (1,2) |
| `max_features` | 10,000, 50,000 |
| `class_weight` | None, 'balanced' |

Best configuration is selected by **macro F1** on the validation set (not accuracy, to avoid majority-class bias). The selected configuration is then evaluated once on the locked test set.

---

## 5. Task-Specific Considerations

### 5.1 Severity

- 4 classes, 21,479 usable rows
- Minimum class size: Critical (852) — sufficient for stratified splitting
- Expected challenge: Medium dominance (78%) will inflate accuracy even for a majority-class predictor. Macro F1 is the primary metric.
- Feasibility assessment: With 21,479 training examples and TF-IDF features, 80% accuracy is plausible. The Netbeans/Mozilla bugs use more technical language that maps more cleanly to severity. The main risk is Low recall (Low bugs have no distinctive vocabulary).

### 5.2 Priority

- 5 classes, 19,839 usable rows (1,661 excluded for missing priority)
- Minimum class size: P4 (655) — marginal but sufficient
- Expected challenge: P3 dominance (75%) and the fact that 57/83 rule errors are FALLBACK (no keyword fires) suggests the descriptions simply do not contain priority-discriminating vocabulary. ML may learn latent patterns (e.g., enhancement requests → P5, blocker language → P1) that keywords miss.
- Feasibility assessment: 80% accuracy is uncertain. P3 majority-class accuracy is ~75%; reaching 80% requires correctly classifying some P1/P2/P4/P5 cases. With balanced class weights and bigrams, this is achievable but not guaranteed.

### 5.3 Component

- 1,000 distinct classes in the full dataset
- Top 40 components cover the majority of records; the remaining 960 are sparse
- **Restriction strategy**: Experiment will be run on the **top-50 components by frequency** (covering ~85% of records). Records with rare components are excluded from the component experiment only.
- Case normalization: all component labels will be lowercased before training and evaluation to eliminate `UI` vs `ui` inconsistency. The normalized-match metric from Batch 2 will be used as the primary component metric.
- Feasibility assessment: 80% exact-match accuracy on 1,000 classes is not realistic. On top-50 classes with case normalization, 80% is plausible. The plan will report both exact-match and normalized-match accuracy.

---

## 6. Leakage Prevention

| Risk | Mitigation |
|---|---|
| Description leakage (identical text in train and test) | Remove all 511 full-dataset rows whose description matches any eval set description before splitting |
| Near-duplicate leakage (paraphrased descriptions) | Not addressed in this experiment (no fuzzy deduplication); noted as a limitation |
| Vectorizer leakage | Fit `TfidfVectorizer` on training set only; transform validation and test sets using the fitted object |
| Label leakage | Labels are read from `bugs_final.csv` columns only; no test labels are used during training |
| Eval set contamination | `m2_4_eval_set.csv` bug_ids are excluded from the training pool by explicit ID filtering |
| Hyperparameter leakage | Model selection is done on the validation set; the locked test set is evaluated exactly once per task |

---

## 7. Evaluation Criteria

### 7.1 Primary Metrics (reported for all three systems × three tasks)

| Metric | Rationale |
|---|---|
| **Accuracy** | Direct comparison to Batch 2 baseline; required for the 80% target |
| **Macro F1** | Primary selection metric; penalizes poor minority-class performance equally |
| **Weighted F1** | Reflects real-world distribution; useful for stakeholder reporting |
| **Per-class Precision, Recall, F1** | Identifies which classes improve or regress |
| **Confusion matrix** | Shows systematic misclassification patterns |

### 7.2 Secondary Metrics

- Mean confidence (for rule-based baseline only, for comparison)
- Component normalized-match accuracy (case-insensitive label comparison)

### 7.3 Reporting Format

Results will be reported in a new file `docs/M2_5_ml_experiment_report.md` after experiments are run. The format will mirror `docs/M2_4_stage_b_batch_2_evaluation_report.md`.

### 7.4 Pass/Fail Criteria

| Task | Pass condition |
|---|---|
| Severity | At least one ML model achieves ≥ 80% accuracy on the locked test set |
| Priority | At least one ML model achieves ≥ 80% accuracy on the locked test set |
| Component | At least one ML model achieves ≥ 80% normalized-match accuracy on the locked test set |

If a task does not reach 80%, the report will document the ceiling and explain why the target is structurally difficult (e.g., P4 has only 655 examples; component has 1,000 classes).

---

## 8. Feasibility Assessment

### 8.1 Severity — Likely Achievable

- 21,479 training examples with 4 classes
- TF-IDF + SVM is well-established for short-text severity classification in bug report literature
- The main obstacle is Low recall (Low bugs have no distinctive vocabulary). With balanced class weights, the model will be forced to learn Low patterns from context rather than keywords.
- **Estimate: 75–85% accuracy is realistic. 80% is achievable.**

### 8.2 Priority — Uncertain

- 19,839 training examples with 5 classes; P3 dominates at 75%
- A majority-class predictor achieves ~75% accuracy by always predicting P3. Reaching 80% requires correctly classifying ~25% of non-P3 cases.
- P4 (655 examples) is the hardest class. Even with balanced weights, 655 training examples for a class with ambiguous vocabulary is marginal.
- The analysis shows 57/83 rule errors are pure FALLBACK — the descriptions contain no priority signal at all. ML may learn weak latent patterns, but the signal-to-noise ratio is low.
- **Estimate: 75–80% accuracy is plausible. 80% is at the boundary and may require additional features (e.g., product, component as categorical features).**

### 8.3 Component — Not Achievable at 80% Exact-Match (1,000 classes)

- 1,000 distinct component labels; the eval set alone has 62 distinct labels
- Many components have fewer than 10 training examples
- 80% exact-match accuracy across 1,000 classes is not achievable with TF-IDF + LR/SVM on short descriptions alone
- **Restricted to top-50 components**: 80% normalized-match accuracy is plausible within the top-50 subset
- **Recommendation**: Report top-50 normalized-match accuracy as the primary component metric. Document the structural impossibility of 80% exact-match on 1,000 classes.

---

## 9. Files and Constraints

### 9.1 Files That Will Be Created (experiment phase only)

| File | Purpose |
|---|---|
| `notebooks/m2_5_severity_experiment.py` | Severity classification experiment script |
| `notebooks/m2_5_priority_experiment.py` | Priority classification experiment script |
| `notebooks/m2_5_component_experiment.py` | Component classification experiment script |
| `docs/M2_5_ml_experiment_report.md` | Results report (after experiments run) |

### 9.2 Files That Will NOT Be Modified

| File | Reason |
|---|---|
| `backend/services/triage_agent.py` | Production agent — not modified until experiments confirm improvement |
| `backend/services/schemas.py` | API contract — unchanged |
| `backend/services/orchestration_service.py` | Orchestration — unchanged |
| `data/processed/bugs_final.csv` | Historical labels — read-only |
| `data/processed/m2_4_eval_set.csv` | Locked test set — read-only |
| `data/processed/m2_4_triage_misclassified.csv` | Existing report data — read-only |
| `data/chroma_db/` | Vector database — not touched |
| `docs/M2_4_*.md` | Existing evaluation reports — not overwritten |
| `tests/test_m2_4_*.py` | Existing tests — not modified |
| `backend/main.py`, `backend/routers/` | API layer — unchanged |
| `backend/static/index.html` | Frontend — unchanged |

### 9.3 Dependencies

No new packages will be installed. The experiment uses only packages already in `requirements.txt` or the Python standard library:
- `pandas`, `numpy` — already used in data processing scripts
- `scikit-learn` — **not currently in `requirements.txt`**; must be confirmed available before running experiments

**Action required before implementation**: Verify `scikit-learn` is importable in this environment. If not available, the experiment cannot proceed without installation.

---

## 10. Summary

| Item | Decision |
|---|---|
| Input feature | `short_description` only (single text field) |
| Models | Rule-based baseline, TF-IDF+LR, TF-IDF+SVM |
| Split | 70/15/15 stratified, deduplication-aware, locked test = m2_4_eval_set.csv |
| Leakage prevention | Remove 511 description-matching rows; fit vectorizer on train only |
| Primary metric | Macro F1 for model selection; accuracy for target comparison |
| Component strategy | Top-50 classes, case-normalized labels |
| 80% target feasibility | Severity: likely; Priority: borderline; Component (exact-match, 1000 classes): not achievable |
| Production files | Not modified at this stage |
