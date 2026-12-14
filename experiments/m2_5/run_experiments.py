"""Milestone 2.5 – Phase 2: Supervised ML Experiments.

Runs TF-IDF + Logistic Regression and TF-IDF + Linear SVM experiments for:
  - Severity classification  (4 classes)
  - Priority classification  (5 classes)
  - Component classification (top-50 classes, case-normalised)

Split strategy (per plan docs/M2_5_ml_experiment_plan.md):
  - Locked test  = data/processed/m2_4_eval_set.csv  (100 rows, never touched during training)
  - Deduplication: remove all full-dataset rows whose description matches any eval description
  - Remaining pool split 70 / 15 stratified by label (seed 42)
  - Vectorizer fitted on training set only

Protection:
  - No production files modified
  - No historical labels altered
  - No ChromaDB touched
  - Locked test set evaluated exactly once per task, after model selection on val set
"""

from __future__ import annotations

import os
import sys
import json
import warnings
from pathlib import Path
from collections import Counter

import numpy as np
import pandas as pd
import joblib

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score, f1_score, precision_score, recall_score,
    classification_report, confusion_matrix,
)
from sklearn.pipeline import Pipeline

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR   = ROOT / "data" / "processed"
EVAL_CSV   = DATA_DIR / "m2_4_eval_set.csv"
FULL_CSV   = DATA_DIR / "bugs_final.csv"
OUT_DIR    = Path(__file__).resolve().parent
MODELS_DIR = OUT_DIR / "models"
MODELS_DIR.mkdir(exist_ok=True)

SEED = 42

# ---------------------------------------------------------------------------
# Label mapping (mirrors triage_agent.py — read-only reference)
# ---------------------------------------------------------------------------
SEVERITY_LABEL_MAP = {
    "blocker": "Critical", "critical": "Critical",
    "s1": "Critical", "s2": "Critical",
    "major": "High", "high": "High",
    "normal": "Medium", "medium": "Medium",
    "minor": "Low", "trivial": "Low",
    "enhancement": "Low", "low": "Low",
}
VALID_PRIORITIES = {"P1", "P2", "P3", "P4", "P5"}

# ---------------------------------------------------------------------------
# Batch 2 rule-based baselines (from docs/M2_4_stage_b_batch_2_evaluation_report.md)
# ---------------------------------------------------------------------------
BATCH2_BASELINE = {
    "severity": {"accuracy": 0.4800, "macro_f1": None},
    "priority": {"accuracy": 0.4556, "macro_f1": None},
    "component_exact": {"accuracy": 0.4800, "macro_f1": None},
    "component_norm":  {"accuracy": 0.5000, "macro_f1": None},
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_data():
    df = pd.read_csv(FULL_CSV).fillna("")
    eval_df = pd.read_csv(EVAL_CSV).fillna("")
    return df, eval_df


def _dedup_pool(df: pd.DataFrame, eval_df: pd.DataFrame) -> pd.DataFrame:
    """Remove rows whose description matches any eval description, and remove eval bug_ids."""
    eval_descs = set(eval_df["short_description"].str.strip().str.lower())
    eval_ids   = set(eval_df["bug_id"].astype(str))
    mask = (
        ~df["short_description"].str.strip().str.lower().isin(eval_descs) &
        ~df["bug_id"].astype(str).isin(eval_ids)
    )
    removed = (~mask).sum()
    print(f"  Deduplication: removed {removed} rows matching eval set descriptions/ids")
    return df[mask].copy()


def _split(X, y, val_frac=0.15, seed=SEED):
    """70/15 stratified split; caller uses the remaining 15% as test (locked)."""
    val_size = val_frac / (1.0 - val_frac)   # fraction of remaining after val removed
    X_train, X_val, y_train, y_val = train_test_split(
        X, y, test_size=val_frac, stratify=y, random_state=seed
    )
    return X_train, X_val, y_train, y_val


def _grid_search(X_train, y_train, X_val, y_val, task_name: str):
    """
    Small grid search over TF-IDF + LR and TF-IDF + SVM.
    Model selection criterion: macro F1 on validation set.
    Returns best pipeline per model family and their val metrics.
    """
    ngram_options   = [(1, 1), (1, 2)]
    max_feat_options = [10_000, 50_000]
    C_options        = [0.1, 1.0, 10.0]
    cw_options       = [None, "balanced"]

    best = {"LR": None, "SVM": None}
    best_score = {"LR": -1.0, "SVM": -1.0}
    best_params = {"LR": {}, "SVM": {}}

    total = len(ngram_options) * len(max_feat_options) * len(C_options) * len(cw_options) * 2
    done = 0

    for ngram in ngram_options:
        for max_feat in max_feat_options:
            vec = TfidfVectorizer(
                ngram_range=ngram,
                max_features=max_feat,
                sublinear_tf=True,
                min_df=2,
                analyzer="word",
            )
            X_tr_vec = vec.fit_transform(X_train)
            X_val_vec = vec.transform(X_val)

            for C in C_options:
                for cw in cw_options:
                    # Logistic Regression
                    lr = LogisticRegression(C=C, class_weight=cw, max_iter=1000,
                                            solver="lbfgs", multi_class="auto",
                                            random_state=SEED)
                    lr.fit(X_tr_vec, y_train)
                    preds = lr.predict(X_val_vec)
                    score = f1_score(y_val, preds, average="macro", zero_division=0)
                    done += 1
                    if score > best_score["LR"]:
                        best_score["LR"] = score
                        best["LR"] = (vec, lr)
                        best_params["LR"] = {"ngram": ngram, "max_feat": max_feat,
                                              "C": C, "class_weight": cw}

                    # Linear SVM
                    svm = LinearSVC(C=C, class_weight=cw, max_iter=2000,
                                    random_state=SEED)
                    svm.fit(X_tr_vec, y_train)
                    preds = svm.predict(X_val_vec)
                    score = f1_score(y_val, preds, average="macro", zero_division=0)
                    done += 1
                    if score > best_score["SVM"]:
                        best_score["SVM"] = score
                        best["SVM"] = (vec, svm)
                        best_params["SVM"] = {"ngram": ngram, "max_feat": max_feat,
                                               "C": C, "class_weight": cw}

    print(f"  Grid search: {done} configs evaluated")
    for name in ("LR", "SVM"):
        print(f"    Best {name}: {best_params[name]}  val_macro_f1={best_score[name]:.4f}")

    return best, best_params, best_score


def _evaluate(vec, model, X_test, y_test, label_order=None):
    """Return full metrics dict for a fitted (vec, model) pair."""
    X_vec = vec.transform(X_test)
    preds = model.predict(X_vec)
    labels = label_order if label_order else sorted(set(y_test))
    report = classification_report(
        y_test, preds, labels=labels, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_test, preds, labels=labels)
    return {
        "accuracy":    accuracy_score(y_test, preds),
        "macro_f1":    f1_score(y_test, preds, average="macro",    zero_division=0),
        "weighted_f1": f1_score(y_test, preds, average="weighted", zero_division=0),
        "macro_p":     precision_score(y_test, preds, average="macro",    zero_division=0),
        "macro_r":     recall_score(y_test, preds,    average="macro",    zero_division=0),
        "per_class":   {k: v for k, v in report.items()
                        if k not in ("accuracy", "macro avg", "weighted avg")},
        "confusion_matrix": cm.tolist(),
        "labels": labels,
        "predictions": preds.tolist(),
    }


def _majority_baseline(y_train, y_test, label_order=None):
    """Always-predict-majority-class baseline."""
    majority = Counter(y_train).most_common(1)[0][0]
    preds = [majority] * len(y_test)
    labels = label_order if label_order else sorted(set(y_test))
    return {
        "majority_class": majority,
        "accuracy":    accuracy_score(y_test, preds),
        "macro_f1":    f1_score(y_test, preds, average="macro",    zero_division=0),
        "weighted_f1": f1_score(y_test, preds, average="weighted", zero_division=0),
    }


def _save_model(vec, model, name: str):
    path = MODELS_DIR / f"{name}.joblib"
    joblib.dump({"vectorizer": vec, "model": model}, path)
    print(f"  Saved: {path.name}")


def _cm_str(cm, labels):
    """Format confusion matrix as a readable string."""
    col_w = max(len(str(l)) for l in labels) + 2
    header = " " * col_w + "".join(f"{l:>{col_w}}" for l in labels)
    rows = [header]
    for i, row_label in enumerate(labels):
        row = f"{row_label:<{col_w}}" + "".join(f"{cm[i][j]:>{col_w}}" for j in range(len(labels)))
        rows.append(row)
    return "\n".join(rows)


# ===========================================================================
# Task 1: Severity
# ===========================================================================

def run_severity(df: pd.DataFrame, eval_df: pd.DataFrame) -> dict:
    print("\n" + "=" * 70)
    print("TASK 1: SEVERITY CLASSIFICATION")
    print("=" * 70)

    # --- Prepare labels ---
    df = df.copy()
    df["sev_label"] = df["severity"].str.strip().str.lower().map(SEVERITY_LABEL_MAP)
    df = df[df["sev_label"].notna() & (df["short_description"].str.strip() != "")]

    eval_df = eval_df.copy()
    eval_df["sev_label"] = eval_df["expected_severity_raw"].str.strip().str.lower().map(SEVERITY_LABEL_MAP)
    eval_df = eval_df[eval_df["sev_label"].notna()]

    pool = _dedup_pool(df, eval_df)
    print(f"  Pool after dedup: {len(pool)} rows")
    print(f"  Class distribution:\n{pool['sev_label'].value_counts().to_string()}")

    X_pool = pool["short_description"].tolist()
    y_pool = pool["sev_label"].tolist()

    X_train, X_val, y_train, y_val = _split(X_pool, y_pool)
    print(f"  Train: {len(X_train)}  Val: {len(X_val)}")

    X_test = eval_df["short_description"].tolist()
    y_test = eval_df["sev_label"].tolist()
    print(f"  Locked test: {len(X_test)}")

    label_order = ["Critical", "High", "Medium", "Low"]

    # --- Majority baseline ---
    maj = _majority_baseline(y_train, y_test, label_order)
    print(f"\n  Majority baseline (always '{maj['majority_class']}'):")
    print(f"    accuracy={maj['accuracy']:.4f}  macro_f1={maj['macro_f1']:.4f}")

    # --- Grid search ---
    print("\n  Running grid search...")
    best, best_params, best_val_score = _grid_search(X_train, y_train, X_val, y_val, "severity")

    # --- Evaluate best models on locked test ---
    results = {}
    for name, (vec, model) in best.items():
        m = _evaluate(vec, model, X_test, y_test, label_order)
        results[name] = m
        _save_model(vec, model, f"severity_{name}")
        print(f"\n  {name} on locked test:")
        print(f"    accuracy={m['accuracy']:.4f}  macro_f1={m['macro_f1']:.4f}  "
              f"weighted_f1={m['weighted_f1']:.4f}")
        print(f"    macro_precision={m['macro_p']:.4f}  macro_recall={m['macro_r']:.4f}")
        print(f"    Per-class F1:")
        for cls in label_order:
            pc = m["per_class"].get(cls, {})
            print(f"      {cls:<10} P={pc.get('precision',0):.3f}  "
                  f"R={pc.get('recall',0):.3f}  F1={pc.get('f1-score',0):.3f}  "
                  f"n={pc.get('support',0)}")
        print(f"    Confusion matrix (rows=true, cols=pred):")
        print("    " + _cm_str(m["confusion_matrix"], label_order).replace("\n", "\n    "))

    results["majority_baseline"] = maj
    results["batch2_baseline"] = BATCH2_BASELINE["severity"]
    results["best_params"] = best_params
    results["best_val_macro_f1"] = best_val_score
    results["label_order"] = label_order
    results["train_size"] = len(X_train)
    results["val_size"] = len(X_val)
    results["test_size"] = len(X_test)
    return results


# ===========================================================================
# Task 2: Priority
# ===========================================================================

def run_priority(df: pd.DataFrame, eval_df: pd.DataFrame) -> dict:
    print("\n" + "=" * 70)
    print("TASK 2: PRIORITY CLASSIFICATION")
    print("=" * 70)

    df = df.copy()
    df["pri_label"] = df["priority"].str.strip().str.upper()
    df = df[df["pri_label"].isin(VALID_PRIORITIES) &
            (df["short_description"].str.strip() != "")]

    eval_df = eval_df.copy()
    eval_df["pri_label"] = eval_df["expected_priority_raw"].str.strip().str.upper()
    eval_df = eval_df[eval_df["pri_label"].isin(VALID_PRIORITIES)]

    pool = _dedup_pool(df, eval_df)
    print(f"  Pool after dedup: {len(pool)} rows")
    print(f"  Class distribution:\n{pool['pri_label'].value_counts().to_string()}")

    X_pool = pool["short_description"].tolist()
    y_pool = pool["pri_label"].tolist()

    X_train, X_val, y_train, y_val = _split(X_pool, y_pool)
    print(f"  Train: {len(X_train)}  Val: {len(X_val)}")

    X_test = eval_df["short_description"].tolist()
    y_test = eval_df["pri_label"].tolist()
    print(f"  Locked test: {len(X_test)}")

    label_order = ["P1", "P2", "P3", "P4", "P5"]

    maj = _majority_baseline(y_train, y_test, label_order)
    print(f"\n  Majority baseline (always '{maj['majority_class']}'):")
    print(f"    accuracy={maj['accuracy']:.4f}  macro_f1={maj['macro_f1']:.4f}")

    print("\n  Running grid search...")
    best, best_params, best_val_score = _grid_search(X_train, y_train, X_val, y_val, "priority")

    results = {}
    for name, (vec, model) in best.items():
        m = _evaluate(vec, model, X_test, y_test, label_order)
        results[name] = m
        _save_model(vec, model, f"priority_{name}")
        print(f"\n  {name} on locked test:")
        print(f"    accuracy={m['accuracy']:.4f}  macro_f1={m['macro_f1']:.4f}  "
              f"weighted_f1={m['weighted_f1']:.4f}")
        print(f"    macro_precision={m['macro_p']:.4f}  macro_recall={m['macro_r']:.4f}")
        print(f"    Per-class F1:")
        for cls in label_order:
            pc = m["per_class"].get(cls, {})
            print(f"      {cls:<4} P={pc.get('precision',0):.3f}  "
                  f"R={pc.get('recall',0):.3f}  F1={pc.get('f1-score',0):.3f}  "
                  f"n={pc.get('support',0)}")
        print(f"    Confusion matrix (rows=true, cols=pred):")
        print("    " + _cm_str(m["confusion_matrix"], label_order).replace("\n", "\n    "))

    results["majority_baseline"] = maj
    results["batch2_baseline"] = BATCH2_BASELINE["priority"]
    results["best_params"] = best_params
    results["best_val_macro_f1"] = best_val_score
    results["label_order"] = label_order
    results["train_size"] = len(X_train)
    results["val_size"] = len(X_val)
    results["test_size"] = len(X_test)
    return results


# ===========================================================================
# Task 3: Component
# ===========================================================================

def run_component(df: pd.DataFrame, eval_df: pd.DataFrame) -> dict:
    print("\n" + "=" * 70)
    print("TASK 3: COMPONENT CLASSIFICATION")
    print("=" * 70)

    df = df.copy()
    df["comp_norm"] = df["component"].str.strip().str.lower()
    df = df[df["comp_norm"].str.strip() != ""]

    eval_df = eval_df.copy()
    eval_df["comp_norm"] = eval_df["expected_component_raw"].str.strip().str.lower()

    # --- Full dataset component analysis ---
    comp_counts = df["comp_norm"].value_counts()
    print(f"\n  Full dataset: {len(comp_counts)} distinct components (case-normalised)")
    print(f"  Top 20 components:")
    for comp, cnt in comp_counts.head(20).items():
        print(f"    {comp:<35} {cnt:>5}")

    # --- Top-50 restriction ---
    top50 = set(comp_counts.head(50).index)
    coverage = comp_counts.head(50).sum() / len(df)
    print(f"\n  Top-50 components cover {coverage:.1%} of full dataset ({comp_counts.head(50).sum()} rows)")

    df_top50 = df[df["comp_norm"].isin(top50)].copy()
    eval_top50 = eval_df[eval_df["comp_norm"].isin(top50)].copy()
    print(f"  Eval records in top-50: {len(eval_top50)} / {len(eval_df)}")

    pool = _dedup_pool(df_top50, eval_df)
    print(f"  Pool after dedup (top-50): {len(pool)} rows")

    X_pool = pool["short_description"].tolist()
    y_pool = pool["comp_norm"].tolist()

    X_train, X_val, y_train, y_val = _split(X_pool, y_pool)
    print(f"  Train: {len(X_train)}  Val: {len(X_val)}")

    X_test_top50 = eval_top50["short_description"].tolist()
    y_test_top50 = eval_top50["comp_norm"].tolist()
    print(f"  Locked test (top-50 only): {len(X_test_top50)}")

    # Also prepare full eval set for full-dataset accuracy
    X_test_full = eval_df["short_description"].tolist()
    y_test_full = eval_df["comp_norm"].tolist()

    label_order = sorted(top50)

    maj = _majority_baseline(y_train, y_test_top50, label_order)
    print(f"\n  Majority baseline (always '{maj['majority_class']}'):")
    print(f"    accuracy={maj['accuracy']:.4f}  macro_f1={maj['macro_f1']:.4f}")

    print("\n  Running grid search (top-50 classes)...")
    best, best_params, best_val_score = _grid_search(X_train, y_train, X_val, y_val, "component")

    results = {}
    for name, (vec, model) in best.items():
        # Evaluate on top-50 test subset
        m_top50 = _evaluate(vec, model, X_test_top50, y_test_top50, label_order)

        # Evaluate on full eval set (predict for all 100 records)
        X_full_vec = vec.transform(X_test_full)
        preds_full = model.predict(X_full_vec)
        # Exact match
        exact_acc = sum(p == t for p, t in zip(preds_full, y_test_full)) / len(y_test_full)
        # Normalised match (already lowercased, so same as exact here)
        norm_acc = exact_acc

        results[name] = {
            "top50": m_top50,
            "full_eval_exact_accuracy": exact_acc,
            "full_eval_norm_accuracy": norm_acc,
        }
        _save_model(vec, model, f"component_{name}")

        print(f"\n  {name} — top-50 test subset ({len(X_test_top50)} records):")
        print(f"    accuracy={m_top50['accuracy']:.4f}  macro_f1={m_top50['macro_f1']:.4f}  "
              f"weighted_f1={m_top50['weighted_f1']:.4f}")
        print(f"    macro_precision={m_top50['macro_p']:.4f}  macro_recall={m_top50['macro_r']:.4f}")
        print(f"\n  {name} — full eval set (100 records, all components):")
        print(f"    exact_accuracy={exact_acc:.4f}  norm_accuracy={norm_acc:.4f}")

        # Per-class F1 for top-20 most frequent in test
        test_comp_counts = Counter(y_test_top50)
        top_test_classes = [c for c, _ in test_comp_counts.most_common(20)]
        print(f"    Per-class F1 (top-20 by test frequency):")
        for cls in top_test_classes:
            pc = m_top50["per_class"].get(cls, {})
            print(f"      {cls:<30} P={pc.get('precision',0):.3f}  "
                  f"R={pc.get('recall',0):.3f}  F1={pc.get('f1-score',0):.3f}  "
                  f"n={pc.get('support',0)}")

    results["majority_baseline"] = maj
    results["batch2_baseline_exact"] = BATCH2_BASELINE["component_exact"]
    results["batch2_baseline_norm"]  = BATCH2_BASELINE["component_norm"]
    results["best_params"] = best_params
    results["best_val_macro_f1"] = best_val_score
    results["top50_classes"] = sorted(top50)
    results["top50_coverage"] = float(coverage)
    results["eval_in_top50"] = len(eval_top50)
    results["train_size"] = len(X_train)
    results["val_size"] = len(X_val)
    results["test_size_top50"] = len(X_test_top50)
    results["test_size_full"] = len(X_test_full)
    return results


# ===========================================================================
# Main
# ===========================================================================

def main():
    print("Loading datasets...")
    df, eval_df = _load_data()
    print(f"  Full dataset: {len(df)} rows")
    print(f"  Eval set:     {len(eval_df)} rows")

    sev_results  = run_severity(df, eval_df)
    pri_results  = run_priority(df, eval_df)
    comp_results = run_component(df, eval_df)

    # Save raw results as JSON
    all_results = {
        "severity":  sev_results,
        "priority":  pri_results,
        "component": comp_results,
    }
    # Convert numpy types for JSON serialisation
    def _convert(obj):
        if isinstance(obj, (np.integer,)):  return int(obj)
        if isinstance(obj, (np.floating,)): return float(obj)
        if isinstance(obj, np.ndarray):     return obj.tolist()
        raise TypeError(f"Not serialisable: {type(obj)}")

    results_path = OUT_DIR / "results.json"
    with open(results_path, "w") as f:
        json.dump(all_results, f, indent=2, default=_convert)
    print(f"\nResults saved to {results_path}")

    # --- Summary ---
    print("\n" + "=" * 70)
    print("SUMMARY — LOCKED TEST SET RESULTS")
    print("=" * 70)
    print(f"\n{'Task':<12} {'Model':<6} {'Accuracy':>10} {'Macro F1':>10} {'Wtd F1':>10}  vs Batch2")
    print("-" * 60)

    for task, res, b2_key in [
        ("Severity",  sev_results,  "severity"),
        ("Priority",  pri_results,  "priority"),
    ]:
        b2_acc = BATCH2_BASELINE[b2_key]["accuracy"]
        for name in ("LR", "SVM"):
            m = res[name]
            delta = m["accuracy"] - b2_acc
            sign = "+" if delta >= 0 else ""
            print(f"  {task:<10} {name:<6} {m['accuracy']:>10.4f} {m['macro_f1']:>10.4f} "
                  f"{m['weighted_f1']:>10.4f}  ({sign}{delta:.4f} vs {b2_acc:.4f})")

    b2_exact = BATCH2_BASELINE["component_exact"]["accuracy"]
    b2_norm  = BATCH2_BASELINE["component_norm"]["accuracy"]
    for name in ("LR", "SVM"):
        m = comp_results[name]
        exact = m["full_eval_exact_accuracy"]
        norm  = m["full_eval_norm_accuracy"]
        top50_acc = m["top50"]["accuracy"]
        d_exact = exact - b2_exact
        sign = "+" if d_exact >= 0 else ""
        print(f"  {'Component':<10} {name:<6} exact={exact:.4f} norm={norm:.4f} "
              f"top50={top50_acc:.4f}  ({sign}{d_exact:.4f} vs {b2_exact:.4f})")

    print("\n80% target check:")
    for task, res, b2_key in [("Severity", sev_results, "severity"),
                               ("Priority", pri_results, "priority")]:
        for name in ("LR", "SVM"):
            acc = res[name]["accuracy"]
            status = "PASS" if acc >= 0.80 else "FAIL"
            print(f"  {task} {name}: {acc:.4f}  [{status}]")
    for name in ("LR", "SVM"):
        top50_acc = comp_results[name]["top50"]["accuracy"]
        norm_acc  = comp_results[name]["full_eval_norm_accuracy"]
        status_top50 = "PASS" if top50_acc >= 0.80 else "FAIL"
        status_norm  = "PASS" if norm_acc  >= 0.80 else "FAIL"
        print(f"  Component {name} top-50: {top50_acc:.4f}  [{status_top50}]")
        print(f"  Component {name} norm:   {norm_acc:.4f}   [{status_norm}]")

    return all_results


if __name__ == "__main__":
    main()
