
# Milestone 2.5 — Context-Aware Classification Experiment Plan

## 1. Objective

Close the remaining accuracy gap to the 80% target for severity and priority
classification, and improve component classification beyond the Batch 2 ML
results, by adding contextual (categorical) features and project-conditioned
prediction to the existing TF-IDF text-only models.

The Batch 2 ML experiments (docs/M2_5_ml_experiment_results.md) established:

| Task | Best ML Model | Accuracy | 80% Target | Gap |
|------|--------------|----------|------------|-----|
| Severity | TF-IDF + SVM | 0.7500 | ≥ 0.80 | 0.0500 |
| Priority | TF-IDF + SVM | 0.7667 | ≥ 0.80 | 0.0333 |
| Component (top-50) | TF-IDF + LR | 0.6269 | ≥ 0.80 | 0.1731 |
| Component (full, exact) | TF-IDF + LR | 0.4200 | ≥ 0.80 | 0.3800 |

The results report (Section 8) identifies the primary remaining opportunities:

- Severity/Priority: Add product and source_project as categorical features
  (one-hot encoded, concatenated with TF-IDF). Eclipse bugs have different
  severity distributions than Mozilla bugs. Project context may disambiguate
  neutral-language descriptions.
- Component: Project-conditioned prediction (component labels are project-specific
  — ui in Eclipse ≠ ui in OpenOffice), hierarchical classification, and ChromaDB
  similarity fallback for rare components.

This plan covers the context-aware experiment design only. No production files,
datasets, ChromaDB, or previous reports will be modified.

## 2. Dataset and Features

### 2.1 Source Data

- `data/processed/bugs_final.csv` — 21,500 rows, 18 columns (read-only)
- `data/processed/m2_4_eval_set.csv` — 100-row locked test set (read-only, never
  used for training or tuning)

### 2.2 Features Under Investigation

| Feature | Type | Source Column | Treatment |
|---------|------|---------------|-----------|
| short_description | Text | short_description | TF-IDF word n-grams, fitted on training only |
| product | Categorical | product | One-hot encoded (top-N by frequency, rest → "other") |
| source_project | Categorical | source_project | One-hot encoded (4 values: Eclipse, Openoffice, Netbeans, Mozilla) |
| Combined | Text + Categorical | Both above | TF-IDF + one-hot, concatenated via ColumnTransformer or FeatureUnion |

### 2.3 Categorical Encoding Strategy

- source_project has only 4 values — one-hot encode all 4.
- product has ~100+ distinct values with a long tail. One-hot encode the top-20
  products by frequency; map all others to "other" and add one indicator column.
  This avoids the curse of dimensionality while retaining signal for the most
  frequent products.
- All categorical features are fitted on the training set only (categories
  learned from train, applied to val/test).
- Unknown categories in val/test map to "other".

## 3. Split Strategy

### 3.1 Three-Way Split with New Holdout

The existing Batch 2 setup uses a 70/15 train/val split with the locked
m2_4_eval_set.csv as test. For context-aware experiments, we introduce a new
untouched final holdout to prevent any possibility of hyperparameter leakage
from repeated evaluation on the locked test set.

```
Full dataset (21,500 rows)
│
├── Locked test set: m2_4_eval_set.csv (100 rows)
│   └── Excluded from ALL training, validation, and holdout
│   └── Used only for final comparison against Batch 2 results
│
├── Deduplication step:
│   ├── Remove all rows whose short_description matches any eval description (511 rows)
│   └── Remove eval bug_ids from the pool
│
└── Remaining pool (~20,889 rows)
    ├── Training set: 60% stratified by label → ~12,533 rows
    ├── Validation set: 20% stratified by label → ~4,178 rows   (model selection)
    └── Holdout set: 20% stratified by label → ~4,178 rows     (final untouched evaluation)
```

Stratification key:
- Severity: sev_mapped (Critical, High, Medium, Low)
- Priority: priority (P1–P5 only)
- Component: component label (top-50 classes only, see Section 6)

Implementation: Use sklearn.model_selection.train_test_split with stratify=.
Two sequential splits:
1. Split pool into train+val (80%) vs holdout (20%), stratified.
2. Split train+val into train (75% of 80% = 60% of pool) vs val (25% of 80% =
   20% of pool), stratified.

The holdout is evaluated exactly once, after all model selection is complete on
the validation set. The locked m2_4_eval_set.csv is evaluated exactly once for
comparison with Batch 2.

### 3.2 Why Not Reuse the Batch 2 Split Alone

The Batch 2 split already uses m2_4_eval_set.csv as the final test. Running
context-aware experiments and tuning hyperparameters against that same test set
risks subtle overfitting to the test set through repeated evaluation. The new
holdout provides an independent final accuracy estimate. The locked test set is
retained for apples-to-apples comparison with the Batch 2 results table.

## 4. Model Comparison Plan

Four systems will be compared for severity and priority. Three systems for
component.

### 4.1 Severity and Priority — Four Systems

| System | Features | Description |
|--------|----------|-------------|
| S1 | TF-IDF text only | Baseline: TF-IDF + LR/SVM (same as Batch 2) |
| S2 | TF-IDF + product | TF-IDF text + one-hot encoded product |
| S3 | TF-IDF + source_project | TF-IDF text + one-hot encoded source_project |
| S4 | TF-IDF + product + source_project | TF-IDF text + both categorical features combined |

For each system, both Logistic Regression and Linear SVM will be evaluated.
Model selection by macro F1 on the validation set.

### 4.2 Component — Three Approaches

| Approach | Description |
|----------|-------------|
| C1 | Project-conditioned prediction | Train a separate model per source_project (4 models). At inference, route by the bug's source_project. Reduces effective class count per model. |
| C2 | Hierarchical classification | Stage 1: predict source_project from text. Stage 2: predict component within the predicted project using a project-specific model. |
| C3 | ChromaDB similarity fallback for rare components | ML model for top-50 components; for descriptions with low ML confidence or rare-component likelihood, fall back to ChromaDB similarity search (read-only, existing collection). |

All component experiments use top-50 component restriction with case-normalized
labels, consistent with Batch 2.

### 4.3 Feature Engineering

TF-IDF (same configuration space as Batch 2):
- ngram_range: (1,1) vs (1,2)
- max_features: 10,000 / 50,000
- sublinear_tf: True
- min_df: 2
- analyzer: word

Categorical encoding (new):
- source_project: OneHotEncoder, handle_unknown="ignore", 4 categories
- product: OneHotEncoder on top-20 + "other" bucket, handle_unknown="ignore"

Combined features: ColumnTransformer or FeatureUnion combining TF-IDF text
pipeline with OneHotEncoder categorical pipeline, then fed into LR or SVM.

### 4.4 Hyperparameter Search

Grid search on the validation set (macro F1 as selection criterion):

| Parameter | Values |
|-----------|--------|
| ngram_range | (1,1), (1,2) |
| max_features | 10,000, 50,000 |
| C | 0.1, 1.0, 10.0 |
| class_weight | None, "balanced" |
| product_top_n | 10, 20 (for S2/S4) |

Total configurations: 2 × 2 × 3 × 2 × 2 = 48 per model family (LR, SVM) per
system (S1–S4).

## 5. Task-Specific Considerations

### 5.1 Severity

- 4 classes, ~21,479 usable rows (21 blank-severity rows excluded)
- Class distribution: Medium 78.1%, Low 12.5%, High 5.4%, Critical 4.0%
- Batch 2 best: SVM 75%. Gap: 5%.
- Hypothesis: product and source_project provide signal for severity when
  description text is neutral. E.g., Mozilla bugs may have different severity
  language than Eclipse bugs.
- Primary risk: Low recall remains poor (Low bugs use neutral vocabulary).

### 5.2 Priority

- 5 classes, ~19,839 usable rows (1,661 missing-priority rows excluded)
- Class distribution: P3 74.9%, P5 11.0%, P2 5.6%, P1 5.3%, P4 3.3%
- Batch 2 best: SVM 76.67%. Gap: 3.33%.
- Hypothesis: product may distinguish P1/P2/P4 from P3 (e.g., critical product
  modules → higher priority).
- Primary risk: P2 and P4 remain hard due to small support and ambiguous vocabulary.

### 5.3 Component

- 1,000 distinct classes; top-50 restriction covers ~60.9% of dataset
- Batch 2 best top-50: LR 62.69%. Gap: 17.31%.
- Batch 2 full-eval exact: LR 42%. Gap: 38%.
- Project-conditioned (C1): Component labels are project-specific. ui in Eclipse
  means something different from ui in OpenOffice. A per-project model reduces
  the effective class count and avoids cross-project label confusion.
- Hierarchical (C2): Predict project first, then component within project. The
  project prediction is easier (4 classes, high accuracy expected) and constrains
  the component space.
- ChromaDB fallback (C3): For rare components (outside top-50) or low-confidence
  ML predictions, use ChromaDB similarity search (read-only) to retrieve similar
  historical bugs and vote on component. This does not require regenerating
  embeddings.

## 6. Leakage Prevention

| Risk | Mitigation |
|------|------------|
| Description leakage (identical text in train/val/test/holdout) | Remove all 511 rows whose description matches any eval description before splitting. Deduplicate within the pool as well (identical descriptions assigned to same split). |
| Near-duplicate leakage | Not addressed with fuzzy matching (noted as limitation); exact-description dedup only. |
| Vectorizer leakage | Fit TfidfVectorizer on training set only. Transform val/holdout/test with the fitted object. |
| Categorical encoder leakage | Fit OneHotEncoder on training set only. Unknown categories in val/holdout/test map to "other" / all-zeros. |
| Label leakage | Labels read from bugs_final.csv columns only. No test/holdout labels used during training. |
| Eval set contamination | m2_4_eval_set.csv bug_ids excluded from training pool by explicit ID filter. |
| Holdout contamination | Holdout is never used during training or hyperparameter selection. Evaluated exactly once after model selection. |
| Hyperparameter leakage | Model selection on validation set only. Holdout and locked test evaluated once each. |
| ChromaDB leakage | ChromaDB is read-only; no new embeddings generated. Similarity search used only as fallback (C3), never as training signal. |

## 7. Evaluation Criteria

### 7.1 Metrics (Reported for Every System × Task)

| Metric | Purpose |
|--------|---------|
| Accuracy | Direct comparison to Batch 2 baseline; required for 80% target |
| Macro F1 | Primary model-selection metric; penalizes poor minority-class performance |
| Weighted F1 | Reflects real-world class distribution |
| Macro Precision | Per-class precision averaged equally |
| Macro Recall | Per-class recall averaged equally |
| Per-class Precision, Recall, F1 | Identifies which classes improve or regress |
| Confusion matrix | Shows systematic misclassification patterns |

### 7.2 Component-Specific Metrics

- Full component exact-match: Accuracy across all 100 eval records (including
  components outside top-50, which count as incorrect if the model cannot predict
  them).
- Top-N accuracy: Top-50 subset exact-match accuracy (67 eval records in top-50).
- Report both separately, as required.

### 7.3 Reporting Format

Results will be reported in a new file docs/M2_5_context_aware_experiment_results.md
after experiments are run. The format will mirror docs/M2_5_ml_experiment_results.md
and docs/M2_4_stage_b_batch_2_evaluation_report.md.

### 7.4 Pass/Fail Criteria

| Task | Pass Condition |
|------|---------------|
| Severity | At least one context-aware model achieves ≥ 80% accuracy on the locked test set OR on the holdout |
| Priority | At least one context-aware model achieves ≥ 80% accuracy on the locked test set OR on the holdout |
| Component | At least one approach achieves ≥ 80% top-50 exact-match accuracy on the locked test set |

If a task does not reach 80%, the report will document the ceiling and explain
why the target is structurally difficult.

## 8. Files and Constraints

### 8.1 Files to Be Created

| File | Purpose |
|------|---------|
| docs/M2_5_context_aware_experiment_plan.md | This plan (created now) |
| experiments/m2_5/run_context_aware_experiments.py | Experiment pipeline for context-aware classification |
| docs/M2_5_context_aware_experiment_results.md | Results report (after experiments run) |
| experiments/m2_5/models/context_aware_*.joblib | Saved models and vectorizers (after experiments run) |

### 8.2 Files That Will NOT Be Modified

| File | Reason |
|------|--------|
| backend/services/triage_agent.py | Production agent — not modified until experiments confirm improvement |
| backend/services/schemas.py | API contract — unchanged |
| backend/services/orchestration_service.py | Orchestration — unchanged |
| backend/routers/*.py | API routes — unchanged |
| data/processed/bugs_final.csv | Historical labels — read-only |
| data/processed/m2_4_eval_set.csv | Locked test set — read-only |
| data/processed/m2_4_triage_misclassified.csv | Existing report data — read-only |
| data/chroma_db/ | Vector database — not touched, not regenerated |
| docs/M2_5_ml_experiment_plan.md | Previous plan — not overwritten |
| docs/M2_5_ml_experiment_results.md | Previous results — not overwritten |
| docs/M2_4_*.md | Existing evaluation reports — not overwritten |
| tests/test_m2_4_*.py, tests/test_m2_5_*.py | Existing tests — not modified |
| experiments/m2_5/run_experiments.py | Previous experiment script — not modified |
| experiments/m2_5/results.json | Previous results — not modified |
| experiments/m2_5/models/*.joblib | Previous models — not modified |

### 8.3 Dependencies

No new packages will be installed. The experiment uses only packages already
available:
- pandas, numpy — already in use
- scikit-learn 1.7.1 — confirmed available (used in Batch 2 experiments)
- joblib — confirmed available

ColumnTransformer, OneHotEncoder, FeatureUnion, hstack from scikit-learn will
be used for combining text and categorical features.

## 9. Protection Rules Compliance

| Rule | Compliance |
|------|------------|
| Do not modify production agents yet | Plan only; no changes to triage_agent.py |
| Do not change API contracts or orchestration | No changes to schemas, routers, or orchestration service |
| Do not overwrite previous evaluation reports | New results file; existing M2_5 and M2_4 reports untouched |
| Do not regenerate ChromaDB or embeddings | ChromaDB used read-only as fallback (C3) only |
| Do not delete or modify historical datasets | All CSV files read-only |
| Do not install unnecessary dependencies | Only scikit-learn, pandas, numpy, joblib (all already available) |

## 10. Summary of Current Status

| Item | Status |
|------|--------|
| Triage Agent implemented | Complete |
| Log Analysis Agent implemented | Complete |
| Duplicate Detection Agent implemented | Complete |
| Triage tests (17/17) | Passed |
| Duplicate Detection tests (14/14) | Passed |
| Orchestration tests (16/16) | Passed |
| Duplicate Detection API checks (39/39) | Passed |
| M2_5 ML experiment plan | Complete (docs/M2_5_ml_experiment_plan.md) |
| M2_5 ML experiments run | Complete (experiments/m2_5/run_experiments.py) |
| M2_5 ML experiment results | Complete (docs/M2_5_ml_experiment_results.md) |
| M2_5 context-aware experiment plan | Complete (this document) |
| M2_5 context-aware experiments | Pending |
| M2_5 context-aware results report | Pending |

## 11. Recommended Next Implementation Steps

1. Create experiments/m2_5/run_context_aware_experiments.py implementing:
   - Three-way split (train/val/holdout) with deduplication and locked test exclusion
   - TF-IDF + categorical feature combination (ColumnTransformer/FeatureUnion)
   - Four severity/priority systems (S1–S4) × LR/SVM
   - Three component approaches (C1–C3)
   - Grid search with macro F1 selection on validation set
   - Holdout evaluation (once, after model selection)
   - Locked test set evaluation (once, for Batch 2 comparison)
   - Model/vectorizer persistence to experiments/m2_5/models/

2. Run the context-aware experiments.

3. Create docs/M2_5_context_aware_experiment_results.md with full metrics.

4. Compare context-aware results against Batch 2 results table (Section 6 of this plan).

5. Decide whether any context-aware model reaches ≥ 80% and whether to proceed to production integration.