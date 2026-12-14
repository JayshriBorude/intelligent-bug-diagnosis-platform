# Milestone 2.5 – ML Experiment Results

## 1. Scope

Supervised ML experiments for severity, priority, and component classification using TF-IDF + Logistic Regression (LR) and TF-IDF + Linear SVM (SVM). All results are from a single locked evaluation against `data/processed/m2_4_eval_set.csv` (100 records, seed 42). No production files were modified.

---

## 2. Experimental Setup

### 2.1 Environment

| Package | Version |
|---|---|
| scikit-learn | 1.7.1 |
| pandas | 3.0.2 |
| numpy | 2.2.6 |
| joblib | 1.5.1 |

### 2.2 Split Construction

| Step | Detail |
|---|---|
| Locked test set | `m2_4_eval_set.csv` — 100 records, never used for training or tuning |
| Deduplication | Removed all full-dataset rows whose `short_description` matches any eval description or bug_id |
| Severity pool | 20,968 rows after dedup (511 removed) |
| Priority pool | 19,339 rows after dedup (500 removed) |
| Component pool (top-50) | 12,726 rows after dedup (373 removed) |
| Train / Val split | 70% / 15% stratified by label, seed 42 |

### 2.3 Model Selection

Grid search over 48 configurations per task. Selection criterion: **macro F1 on validation set** (not accuracy, to avoid majority-class bias).

| Parameter | Values searched |
|---|---|
| `ngram_range` | (1,1), (1,2) |
| `max_features` | 10,000, 50,000 |
| `C` | 0.1, 1.0, 10.0 |
| `class_weight` | None, 'balanced' |

All vectorizers fitted on training data only. Locked test set evaluated exactly once per task.

### 2.4 Saved Artifacts

All models and vectorizers saved to `experiments/m2_5/models/`:

| File | Contents |
|---|---|
| `severity_LR.joblib` | Best LR vectorizer + model for severity |
| `severity_SVM.joblib` | Best SVM vectorizer + model for severity |
| `priority_LR.joblib` | Best LR vectorizer + model for priority |
| `priority_SVM.joblib` | Best SVM vectorizer + model for priority |
| `component_LR.joblib` | Best LR vectorizer + model for component (top-50) |
| `component_SVM.joblib` | Best SVM vectorizer + model for component (top-50) |
| `results.json` | Full metrics, confusion matrices, per-class scores |

---

## 3. Severity Classification

### 3.1 Dataset

| Split | Rows |
|---|---|
| Training | 17,822 |
| Validation | 3,146 |
| Locked test | 100 (72 Medium, 15 Low, 8 High, 5 Critical) |

Class distribution in training pool: Medium 78.3%, Low 11.4%, High 5.5%, Critical 4.0%.

### 3.2 Best Hyperparameters (selected by val macro F1)

| Model | ngram | max_feat | C | class_weight | Val macro F1 |
|---|---|---|---|---|---|
| LR | (1,2) | 50,000 | 10.0 | balanced | 0.4203 |
| SVM | (1,2) | 10,000 | 1.0 | balanced | 0.4196 |

### 3.3 Locked Test Results

| System | Accuracy | Macro F1 | Weighted F1 | Macro P | Macro R |
|---|---|---|---|---|---|
| Majority baseline (always Medium) | 0.7200 | 0.2093 | 0.5990 | — | — |
| **Batch 2 rule-based** | **0.4800** | — | — | — | — |
| TF-IDF + LR | 0.7300 | 0.5672 | 0.7254 | 0.6009 | 0.5514 |
| TF-IDF + SVM | **0.7500** | 0.5258 | 0.7354 | 0.5758 | 0.5118 |

### 3.4 Per-Class Performance (Locked Test)

**TF-IDF + LR (accuracy 0.7300):**

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| Critical | 0.667 | 0.400 | 0.500 | 5 |
| High | 0.556 | 0.625 | 0.588 | 8 |
| Medium | 0.824 | 0.847 | 0.836 | 72 |
| Low | 0.357 | 0.333 | 0.345 | 15 |

**TF-IDF + SVM (accuracy 0.7500):**

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| Critical | 0.500 | 0.200 | 0.286 | 5 |
| High | 0.556 | 0.625 | 0.588 | 8 |
| Medium | 0.831 | 0.889 | 0.859 | 72 |
| Low | 0.417 | 0.333 | 0.370 | 15 |

### 3.5 Confusion Matrices

**LR (rows = true, cols = predicted):**

```
            Critical  High  Medium  Low
Critical           2     0       0    3
High               0     5       3    0
Medium             1     4      61    6
Low                0     0      10    5
```

**SVM:**

```
            Critical  High  Medium  Low
Critical           1     1       0    3
High               0     5       3    0
Medium             1     3      64    4
Low                0     0      10    5
```

### 3.6 Gain vs Batch 2 Baseline

| Model | Accuracy | Δ vs Batch 2 (0.4800) |
|---|---|---|
| LR | 0.7300 | **+0.2500** |
| SVM | 0.7500 | **+0.2700** |

80% target: **not reached** (best: SVM 0.7500). Gap: 0.0500.

---

## 4. Priority Classification

### 4.1 Dataset

| Split | Rows |
|---|---|
| Training | 16,438 |
| Validation | 2,901 |
| Locked test | 90 (63 P3, 10 P5, 8 P1, 5 P2, 4 P4) — 10 eval records excluded (missing priority) |

Class distribution in training pool: P3 75.8%, P5 11.2%, P2 5.7%, P1 4.0%, P4 3.4%.

### 4.2 Best Hyperparameters

| Model | ngram | max_feat | C | class_weight | Val macro F1 |
|---|---|---|---|---|---|
| LR | (1,2) | 50,000 | 10.0 | None | 0.4733 |
| SVM | (1,2) | 50,000 | 0.1 | balanced | 0.4861 |

### 4.3 Locked Test Results

| System | Accuracy | Macro F1 | Weighted F1 | Macro P | Macro R |
|---|---|---|---|---|---|
| Majority baseline (always P3) | 0.7000 | 0.1647 | 0.5145 | — | — |
| **Batch 2 rule-based** | **0.4556** | — | — | — | — |
| TF-IDF + LR | 0.7333 | 0.4595 | 0.6735 | 0.5294 | 0.4523 |
| TF-IDF + SVM | **0.7667** | **0.5773** | **0.7450** | 0.6346 | 0.5541 |

### 4.4 Per-Class Performance (Locked Test)

**TF-IDF + LR (accuracy 0.7333):**

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| P1 | 0.500 | 0.125 | 0.200 | 8 |
| P2 | 0.000 | 0.000 | 0.000 | 5 |
| P3 | 0.747 | 0.937 | 0.831 | 63 |
| P4 | 1.000 | 1.000 | 1.000 | 4 |
| P5 | 0.400 | 0.200 | 0.267 | 10 |

**TF-IDF + SVM (accuracy 0.7667):**

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| P1 | 0.400 | 0.250 | 0.308 | 8 |
| P2 | 0.500 | 0.200 | 0.286 | 5 |
| P3 | 0.829 | 0.921 | 0.872 | 63 |
| P4 | 1.000 | 1.000 | 1.000 | 4 |
| P5 | 0.444 | 0.400 | 0.421 | 10 |

### 4.5 Confusion Matrices

**LR:**

```
     P1  P2  P3  P4  P5
P1    1   0   7   0   0
P2    0   0   5   0   0
P3    1   0  59   0   3
P4    0   0   0   4   0
P5    0   0   8   0   2
```

**SVM:**

```
     P1  P2  P3  P4  P5
P1    2   1   5   0   0
P2    2   1   1   0   1
P3    1   0  58   0   4
P4    0   0   0   4   0
P5    0   0   6   0   4
```

### 4.6 Gain vs Batch 2 Baseline

| Model | Accuracy | Δ vs Batch 2 (0.4556) |
|---|---|---|
| LR | 0.7333 | **+0.2777** |
| SVM | 0.7667 | **+0.3111** |

80% target: **not reached** (best: SVM 0.7667). Gap: 0.0333.

---

## 5. Component Classification

### 5.1 Dataset Analysis

| Metric | Value |
|---|---|
| Distinct components (case-normalised) | 983 |
| Top-50 components coverage | 60.9% of full dataset (13,099 rows) |
| Eval records in top-50 | 67 / 100 |
| Eval records outside top-50 | 33 / 100 (cannot be predicted by top-50 model) |

Top-20 components by frequency (case-normalised):

| Component | Count |
|---|---|
| ui | 2,036 |
| core | 1,176 |
| code | 876 |
| general | 737 |
| editing | 722 |
| open-import | 434 |
| ci-jenkins | 401 |
| formatting | 388 |
| releng | 365 |
| diagram | 347 |
| editor | 319 |
| source | 318 |
| swt | 292 |
| save-export | 275 |
| af and vp | 224 |
| code model | 218 |
| viewing | 208 |
| -- other -- | 190 |
| debug | 172 |
| ide | 166 |

### 5.2 Split (Top-50 Only)

| Split | Rows |
|---|---|
| Training | 10,817 |
| Validation | 1,909 |
| Locked test (top-50 subset) | 67 |
| Locked test (full eval, all 100) | 100 |

### 5.3 Best Hyperparameters

| Model | ngram | max_feat | C | class_weight | Val macro F1 |
|---|---|---|---|---|---|
| LR | (1,2) | 50,000 | 10.0 | balanced | 0.4988 |
| SVM | (1,2) | 50,000 | 1.0 | None | 0.4998 |

### 5.4 Locked Test Results

**Top-50 subset (67 records):**

| System | Accuracy | Macro F1 | Weighted F1 |
|---|---|---|---|
| Majority baseline (always 'ui') | 0.0448 | 0.0033 | 0.0020 |
| TF-IDF + LR | **0.6269** | **0.4948** | 0.6343 |
| TF-IDF + SVM | 0.5522 | 0.4417 | 0.5422 |

**Full eval set (100 records, all components):**

| System | Exact accuracy | Norm accuracy | Δ vs Batch 2 exact (0.4800) | Δ vs Batch 2 norm (0.5000) |
|---|---|---|---|---|
| Batch 2 rule-based | 0.4800 | 0.5000 | — | — |
| TF-IDF + LR | 0.4200 | 0.4200 | −0.0600 | −0.0800 |
| TF-IDF + SVM | 0.3700 | 0.3700 | −0.1100 | −0.1300 |

### 5.5 Per-Class F1 — LR (top-20 by test frequency)

| Component | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| core | 0.500 | 0.667 | 0.571 | 6 |
| general | 0.800 | 0.667 | 0.727 | 6 |
| editing | 0.714 | 1.000 | 0.833 | 5 |
| diagram | 0.750 | 0.750 | 0.750 | 4 |
| ui | 0.667 | 0.667 | 0.667 | 3 |
| web-platform-tests | 1.000 | 1.000 | 1.000 | 3 |
| performance | 1.000 | 0.667 | 0.800 | 3 |
| source | 0.000 | 0.000 | 0.000 | 3 |
| code | 0.333 | 0.333 | 0.333 | 3 |
| code model | 1.000 | 0.667 | 0.800 | 3 |
| save-export | 0.750 | 1.000 | 0.857 | 3 |
| viewing | 0.333 | 0.333 | 0.333 | 3 |
| formatting | 1.000 | 0.333 | 0.500 | 3 |
| swt | 1.000 | 0.500 | 0.667 | 2 |
| proposals and reviews | 1.000 | 1.000 | 1.000 | 2 |
| editor | 1.000 | 0.500 | 0.667 | 2 |
| project | 0.500 | 0.500 | 0.500 | 2 |
| help | 1.000 | 0.500 | 0.667 | 2 |
| printing | 1.000 | 1.000 | 1.000 | 2 |
| ci-jenkins | 0.000 | 0.000 | 0.000 | 1 |

### 5.6 Why ML Underperforms Batch 2 on Full Eval

The ML models are trained on top-50 components only. 33 of the 100 eval records have components outside the top-50 (e.g., `jgit`, `framework`, `doc`, `ctkdoc`, `wildfly`, `ejb`, `jira`, `he`, `sv`, `programming`). The model cannot predict these classes and assigns them to the nearest top-50 class, which is wrong. The Batch 2 rule-based agent uses ChromaDB similarity fallback which can return any component label from the full 1,000-class space, giving it an advantage on rare components.

80% target: **not reached** on any component metric.

---

## 6. Summary Table

| Task | Model | Accuracy | Macro F1 | Δ vs Batch 2 | 80% Target |
|---|---|---|---|---|---|
| Severity | Majority baseline | 0.7200 | 0.2093 | +0.2400 | FAIL |
| Severity | Batch 2 rule-based | 0.4800 | — | baseline | FAIL |
| Severity | TF-IDF + LR | 0.7300 | 0.5672 | +0.2500 | FAIL |
| Severity | **TF-IDF + SVM** | **0.7500** | 0.5258 | **+0.2700** | FAIL (gap 0.05) |
| Priority | Majority baseline | 0.7000 | 0.1647 | +0.2444 | FAIL |
| Priority | Batch 2 rule-based | 0.4556 | — | baseline | FAIL |
| Priority | TF-IDF + LR | 0.7333 | 0.4595 | +0.2777 | FAIL |
| Priority | **TF-IDF + SVM** | **0.7667** | **0.5773** | **+0.3111** | FAIL (gap 0.033) |
| Component (full, exact) | Batch 2 rule-based | 0.4800 | — | baseline | FAIL |
| Component (full, exact) | TF-IDF + LR | 0.4200 | — | −0.0600 | FAIL |
| Component (full, exact) | TF-IDF + SVM | 0.3700 | — | −0.1100 | FAIL |
| Component (top-50) | **TF-IDF + LR** | **0.6269** | **0.4948** | — | FAIL (gap 0.173) |

---

## 7. Analysis of Results

### 7.1 Severity

Both ML models substantially outperform the Batch 2 rule-based agent (+0.25 to +0.27 accuracy). The SVM reaches 75%, 5 percentage points below the 80% target.

The remaining gap is driven by two persistent failure modes:
- **Low recall is poor (0.333)**: Low-severity bugs use neutral language ("Remove unused...", "Take advantage of...") that is indistinguishable from Medium at the description level. The model correctly identifies that `class_weight='balanced'` helps, but the signal is weak.
- **Critical recall is poor (0.200–0.400)**: Only 5 Critical bugs in the test set; the model sees very few Critical examples relative to Medium. Three of the five Critical bugs have descriptions that contain no critical-severity vocabulary.

The majority-class baseline (always Medium) achieves 72% accuracy, which is higher than the Batch 2 rule-based agent (48%). This confirms the rule-based agent was actively harming accuracy by misfiring keywords on non-Medium bugs.

### 7.2 Priority

The SVM reaches 76.67%, a gain of +0.31 over Batch 2. The gap to 80% is 3.3 percentage points.

Key observations:
- **P4 is perfectly classified (F1=1.000)** by both models. The 4 P4 test cases use vocabulary ("Fix junits", "Sync PR", "CSS Parsing") that the model learned to associate with P4 from training data — something the rule-based agent completely missed.
- **P2 remains the hardest class (F1=0.000–0.286)**. Only 5 P2 test cases; the descriptions overlap heavily with P3 vocabulary. The model predicts P3 for most P2 cases.
- **P1 recall is low (0.125–0.250)**. P1 bugs in the test set use language like "Port bug...", "Collect telemetry...", "Browsertime conditioning..." — none of which contain obvious urgency signals.
- **P5 improves significantly** (F1=0.267–0.421 vs 0.211 in Batch 2). The model learns that enhancement/feature-request language correlates with P5.

The majority-class baseline (always P3) achieves 70% accuracy, again higher than Batch 2 (45.56%), confirming the rule-based agent was actively degrading accuracy.

### 7.3 Component

The ML models outperform the majority baseline (4.5%) substantially on the top-50 subset (55–63%), but underperform the Batch 2 rule-based agent on the full eval set (37–42% vs 48%).

The reason is structural: 33 of 100 eval records have components outside the top-50 training vocabulary. The ML model cannot predict these classes. The Batch 2 agent uses ChromaDB similarity search which covers all 1,000 component labels.

Within the top-50 subset, LR (62.7%) outperforms SVM (55.2%). The best-performing classes are those with distinctive vocabulary: `web-platform-tests` (F1=1.000), `proposals and reviews` (F1=1.000), `printing` (F1=1.000), `editing` (F1=0.833), `save-export` (F1=0.857). The worst are `source` (F1=0.000), `code` (F1=0.333), `viewing` (F1=0.333) — these are generic terms that appear in many different component contexts.

---

## 8. 80% Target Assessment

| Task | Best ML accuracy | Gap to 80% | Achievable with current approach? |
|---|---|---|---|
| Severity | 0.7500 (SVM) | 0.0500 | Possibly, with additional features |
| Priority | 0.7667 (SVM) | 0.0333 | Possibly, with additional features |
| Component (top-50) | 0.6269 (LR) | 0.1731 | Unlikely with text alone |
| Component (full, 983 classes) | 0.4200 (LR) | 0.3800 | No — structural ceiling |

### What would close the remaining gap

**Severity and Priority (gap 3–5%):**
- Adding `product` and `source_project` as categorical features (one-hot encoded, concatenated with TF-IDF) would provide project-level context. Eclipse bugs have different severity distributions than Mozilla bugs.
- Character n-grams (analyzer='char_wb') may capture exception class names and technical tokens that word n-grams miss.
- Ensemble: averaging LR and SVM probability outputs.

**Component:**
- The top-50 restriction is the binding constraint. Expanding to top-200 would cover more eval records but increase class imbalance.
- A hierarchical approach (predict product/project first, then component within project) would reduce the effective number of classes per prediction.
- The fundamental problem is that component labels are project-specific: `ui` in Eclipse means something different from `ui` in OpenOffice. A project-conditioned model would be more appropriate.

---

## 9. Leakage Verification

| Check | Result |
|---|---|
| Eval bug_ids in training pool | 0 (all excluded by ID filter) |
| Eval descriptions in training pool | 0 (all 511 matching rows removed) |
| Vectorizer fitted on test data | No — fitted on training set only |
| Hyperparameters tuned on test data | No — tuned on validation set only |
| Test set evaluated more than once | No — evaluated exactly once per task |

---

## 10. Files Created

| File | Description |
|---|---|
| `experiments/m2_5/run_experiments.py` | Complete experiment pipeline |
| `experiments/m2_5/results.json` | Full metrics, confusion matrices, per-class scores |
| `experiments/m2_5/models/severity_LR.joblib` | Severity LR model + vectorizer |
| `experiments/m2_5/models/severity_SVM.joblib` | Severity SVM model + vectorizer |
| `experiments/m2_5/models/priority_LR.joblib` | Priority LR model + vectorizer |
| `experiments/m2_5/models/priority_SVM.joblib` | Priority SVM model + vectorizer |
| `experiments/m2_5/models/component_LR.joblib` | Component LR model + vectorizer (top-50) |
| `experiments/m2_5/models/component_SVM.joblib` | Component SVM model + vectorizer (top-50) |
| `docs/M2_5_ml_experiment_results.md` | This report |

## 11. Files Not Modified

All production files, historical datasets, evaluation reports, ChromaDB, and API contracts are unchanged. Verified by running the full test suite after experiments completed.
