#!/usr/bin/env python3
"""Milestone 2.5 – Context-Aware Classification Experiments.

Systems (severity / priority): S1 text-only, S2 +product, S3 +source_project,
S4 +product+source_project. Models: LogisticRegression, LinearSVC.
Component approaches: C1 project-conditioned, C2 hierarchical, C3 ChromaDB fallback.
No production files, datasets, ChromaDB, or previous reports are modified.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import joblib
from scipy.sparse import hstack

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.preprocessing import OneHotEncoder
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score, f1_score, precision_score, recall_score,
    classification_report, confusion_matrix,
)

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "processed"
EVAL_CSV = DATA_DIR / "m2_4_eval_set.csv"
FULL_CSV = DATA_DIR / "bugs_final.csv"
OUT_DIR = Path(__file__).resolve().parent
MODELS_DIR = OUT_DIR / "models"
MODELS_DIR.mkdir(exist_ok=True)

SEED = 42

SEVERITY_LABEL_MAP = {
    "blocker": "Critical", "critical": "Critical",
    "s1": "Critical", "s2": "Critical",
    "major": "High", "high": "High",
    "normal": "Medium", "medium": "Medium",
    "minor": "Low", "trivial": "Low",
    "enhancement": "Low", "low": "Low",
}
VALID_PRIORITIES = {"P1", "P2", "P3", "P4", "P5"}
SEVERITY_ORDER = ["Critical", "High", "Medium", "Low"]
PRIORITY_ORDER = ["P1", "P2", "P3", "P4", "P5"]

BATCH2_BASELINE = {
    "severity": {"accuracy": 0.4800, "macro_f1": None},
    "priority": {"accuracy": 0.4556, "macro_f1": None},
    "component_exact": {"accuracy": 0.4800, "macro_f1": None},
    "component_norm": {"accuracy": 0.5000, "macro_f1": None},
}

BATCH2_ML = {
    "severity": {"LR": 0.7300, "SVM": 0.7500},
    "priority": {"LR": 0.7333, "SVM": 0.7667},
    "component_top50": {"LR": 0.6269, "SVM": 0.5522},
    "component_full_exact": {"LR": 0.4200, "SVM": 0.3700},
}

NGRAM_OPTIONS = [(1, 1), (1, 2)]
MAX_FEAT_OPTIONS = [10_000, 50_000]
C_OPTIONS = [0.1, 1.0, 10.0]
CW_OPTIONS = [None, "balanced"]
PRODUCT_TOP_N_OPTIONS = [10, 20]

def _load_data():
    df = pd.read_csv(FULL_CSV).fillna("")
    eval_df = pd.read_csv(EVAL_CSV).fillna("")
    return df, eval_df


def _dedup_pool(df: pd.DataFrame, eval_df: pd.DataFrame) -> pd.DataFrame:
    eval_descs = set(eval_df["short_description"].str.strip().str.lower())
    eval_ids = set(eval_df["bug_id"].astype(str))
    mask = (
        ~df["short_description"].str.strip().str.lower().isin(eval_descs)
        & ~df["bug_id"].astype(str).isin(eval_ids)
    )
    removed = (~mask).sum()
    print(f"  Deduplication: removed {removed} rows matching eval set descriptions/ids")
    return df[mask].copy()


def _three_way_split(X, y, val_frac=0.20, holdout_frac=0.20, seed=SEED):
    X_train_val, X_holdout, y_train_val, y_holdout = train_test_split(
        X, y, test_size=holdout_frac, stratify=y, random_state=seed
    )
    val_adjusted = val_frac / (1.0 - holdout_frac)
    X_train, X_val, y_train, y_val = train_test_split(
        X_train_val, y_train_val, test_size=val_adjusted, stratify=y_train_val, random_state=seed
    )
    return X_train, X_val, X_holdout, y_train, y_val, y_holdout


def _map_product_top_n(train_series, all_series_dict, top_n=20):
    top_products = set(train_series.value_counts().head(top_n).index)

    def _map(s):
        return s if s in top_products else "other"

    result = {}
    for name, series in all_series_dict.items():
        result[name] = series.apply(_map)
    return result, top_products


def _evaluate_predictions(y_true, y_pred, label_order=None):
    labels = label_order if label_order else sorted(set(y_true))
    report = classification_report(
        y_true, y_pred, labels=labels, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    return {
        "accuracy": accuracy_score(y_true, y_pred),
        "macro_f1": f1_score(y_true, y_pred, average="macro", zero_division=0),
        "weighted_f1": f1_score(y_true, y_pred, average="weighted", zero_division=0),
        "macro_p": precision_score(y_true, y_pred, average="macro", zero_division=0),
        "macro_r": recall_score(y_true, y_pred, average="macro", zero_division=0),
        "per_class": {
            k: v for k, v in report.items()
            if k not in ("accuracy", "macro avg", "weighted avg")
        },
        "confusion_matrix": cm.tolist(),
        "labels": labels,
    }


def _majority_baseline(y_train, y_test, label_order=None):
    majority = Counter(y_train).most_common(1)[0][0]
    preds = [majority] * len(y_test)
    labels = label_order if label_order else sorted(set(y_test))
    return {
        "majority_class": majority,
        "accuracy": accuracy_score(y_test, preds),
        "macro_f1": f1_score(y_test, preds, average="macro", zero_division=0),
        "weighted_f1": f1_score(y_test, preds, average="weighted", zero_division=0),
    }


def _save_model(obj, name: str):
    path = MODELS_DIR / f"{name}.joblib"
    joblib.dump(obj, path)
    print(f"  Saved: {path.name}")


def _cm_str(cm, labels):
    col_w = max(len(str(l)) for l in labels) + 2
    header = " " * col_w + "".join(f"{l:>{col_w}}" for l in labels)
    rows = [header]
    for i, row_label in enumerate(labels):
        row = f"{row_label:<{col_w}}" + "".join(f"{cm[i][j]:>{col_w}}" for j in range(len(labels)))
        rows.append(row)
    return "\n".join(rows)

# ---------------------------------------------------------------------------
# Feature building for text + categorical systems (S1-S4)
# ---------------------------------------------------------------------------

def _build_features(system, product_top_n, ngram, max_feat,
                    train_texts, val_texts, holdout_texts, test_texts,
                    train_cat_df, val_cat_df, holdout_cat_df, test_cat_df,
                    fit=True, vec=None, encoders=None):
    """Build sparse feature matrices for train/val/holdout/test.

    system: 'S1'|'S2'|'S3'|'S4'
    product_top_n: int or None (used when system uses product)
    Returns (X_train, X_val, X_holdout, X_test, vec, encoders).
    """
    use_product = system in ("S2", "S4")
    use_sp = system in ("S3", "S4")

    # --- TF-IDF text ---
    if fit:
        vec = TfidfVectorizer(
            ngram_range=ngram, max_features=max_feat,
            sublinear_tf=True, min_df=2, analyzer="word",
        )
        X_tr_text = vec.fit_transform(train_texts)
    else:
        X_tr_text = vec.transform(train_texts)
    X_vl_text = vec.transform(val_texts)
    X_ho_text = vec.transform(holdout_texts)
    X_te_text = vec.transform(test_texts)

    # --- Categorical ---
    encoders = encoders or {}
    cat_blocks_tr = []
    cat_blocks_vl = []
    cat_blocks_ho = []
    cat_blocks_te = []

    if use_product:
        top_n = product_top_n or 20
        # Determine top-N products from training data
        top_products = set(train_cat_df["product"].value_counts().head(top_n).index)

        def _map_prod(s):
            return s if s in top_products else "other"

        train_prod_m = train_cat_df["product"].apply(_map_prod)
        val_prod_m = val_cat_df["product"].apply(_map_prod)
        holdout_prod_m = holdout_cat_df["product"].apply(_map_prod)
        test_prod_m = test_cat_df["product"].apply(_map_prod)

        if fit:
            enc_prod = OneHotEncoder(handle_unknown="ignore", sparse_output=True)
            X_tr_prod = enc_prod.fit_transform(train_prod_m.to_numpy().reshape(-1, 1))
            encoders["product"] = enc_prod
        else:
            enc_prod = encoders["product"]
            X_tr_prod = enc_prod.transform(train_prod_m.to_numpy().reshape(-1, 1))

        X_vl_prod = enc_prod.transform(val_prod_m.to_numpy().reshape(-1, 1))
        X_ho_prod = enc_prod.transform(holdout_prod_m.to_numpy().reshape(-1, 1))
        X_te_prod = enc_prod.transform(test_prod_m.to_numpy().reshape(-1, 1))

        cat_blocks_tr.append(X_tr_prod)
        cat_blocks_vl.append(X_vl_prod)
        cat_blocks_ho.append(X_ho_prod)
        cat_blocks_te.append(X_te_prod)

    if use_sp:
        if fit:
            enc_sp = OneHotEncoder(handle_unknown="ignore", sparse_output=True)
            X_tr_sp = enc_sp.fit_transform(train_cat_df["source_project"].to_numpy().reshape(-1, 1))
            encoders["source_project"] = enc_sp
        else:
            enc_sp = encoders["source_project"]
            X_tr_sp = enc_sp.transform(train_cat_df["source_project"].to_numpy().reshape(-1, 1))

        X_vl_sp = enc_sp.transform(val_cat_df["source_project"].to_numpy().reshape(-1, 1))
        X_ho_sp = enc_sp.transform(holdout_cat_df["source_project"].to_numpy().reshape(-1, 1))
        X_te_sp = enc_sp.transform(test_cat_df["source_project"].to_numpy().reshape(-1, 1))

        cat_blocks_tr.append(X_tr_sp)
        cat_blocks_vl.append(X_vl_sp)
        cat_blocks_ho.append(X_ho_sp)
        cat_blocks_te.append(X_te_sp)

    # --- Combine ---
    if cat_blocks_tr:
        X_train = hstack([X_tr_text] + cat_blocks_tr).tocsr()
        X_val = hstack([X_vl_text] + cat_blocks_vl).tocsr()
        X_holdout = hstack([X_ho_text] + cat_blocks_ho).tocsr()
        X_test = hstack([X_te_text] + cat_blocks_te).tocsr()
    else:
        X_train = X_tr_text
        X_val = X_vl_text
        X_holdout = X_ho_text
        X_test = X_te_text

    return X_train, X_val, X_holdout, X_test, vec, encoders


def _train_model(model_name, C, class_weight, X_train, y_train):
    if model_name == "LR":
        model = LogisticRegression(
            C=C, class_weight=class_weight, max_iter=1000,
            solver="lbfgs", multi_class="auto", random_state=SEED,
        )
    else:
        model = LinearSVC(C=C, class_weight=class_weight, max_iter=2000, random_state=SEED)
    model.fit(X_train, y_train)
    return model

# ---------------------------------------------------------------------------
# Severity and Priority experiments (S1-S4)
# ---------------------------------------------------------------------------

def _run_severity_priority(df, eval_df, task_name):
    """Run S1-S4 context-aware experiment for severity or priority."""
    if task_name == "severity":
        df = df.copy()
        df["label"] = df["severity"].str.strip().str.lower().map(SEVERITY_LABEL_MAP)
        df = df[df["label"].notna() & (df["short_description"].str.strip() != "")]
        eval_df = eval_df.copy()
        eval_df["label"] = eval_df["expected_severity_raw"].str.strip().str.lower().map(SEVERITY_LABEL_MAP)
        eval_df = eval_df[eval_df["label"].notna()]
        label_order = SEVERITY_ORDER
    else:  # priority
        df = df.copy()
        df["label"] = df["priority"].str.strip().str.upper()
        df = df[df["label"].isin(VALID_PRIORITIES) & (df["short_description"].str.strip() != "")]
        eval_df = eval_df.copy()
        eval_df["label"] = eval_df["expected_priority_raw"].str.strip().str.upper()
        eval_df = eval_df[eval_df["label"].isin(VALID_PRIORITIES)]
        label_order = PRIORITY_ORDER

    pool = _dedup_pool(df, eval_df)
    print(f"  Pool after dedup: {len(pool)} rows")
    print(f"  Class distribution:\n{pool['label'].value_counts().to_string()}")

    # Three-way split: train / val / holdout (stratified)
    X_pool_df = pool[["short_description", "product", "source_project"]]
    y_pool = pool["label"].tolist()
    X_tr_df, X_vl_df, X_ho_df, y_train, y_val, y_holdout = _three_way_split(
        X_pool_df, y_pool
    )

    train_texts = X_tr_df["short_description"].tolist()
    val_texts = X_vl_df["short_description"].tolist()
    holdout_texts = X_ho_df["short_description"].tolist()

    test_texts = eval_df["short_description"].tolist()
    y_test = eval_df["label"].tolist()

    test_cat_df = eval_df[["product", "source_project"]] if "product" in eval_df.columns else \
        pd.DataFrame({"product": [""] * len(eval_df), "source_project": eval_df["source_project"]})

    print(f"  Train: {len(train_texts)}  Val: {len(val_texts)}  "
          f"Holdout: {len(holdout_texts)}  Test: {len(test_texts)}")

    results = {}
    for system in ("S1", "S2", "S3", "S4"):
        use_product = system in ("S2", "S4")
        use_sp = system in ("S3", "S4")
        print(f"\n  System {system} (product={use_product}, source_project={use_sp}):")

        best = {"LR": None, "SVM": None}
        best_score = {"LR": -1.0, "SVM": -1.0}
        best_params = {"LR": {}, "SVM": {}}

        top_n_values = PRODUCT_TOP_N_OPTIONS if use_product else [None]

        total_configs = 0
        for ngram in NGRAM_OPTIONS:
            for max_feat in MAX_FEAT_OPTIONS:
                for top_n in top_n_values:
                    (X_train, X_val, X_holdout, X_test_feat,
                     vec, encoders) = _build_features(
                        system, top_n, ngram, max_feat,
                        train_texts, val_texts, holdout_texts, test_texts,
                        X_tr_df, X_vl_df, X_ho_df, test_cat_df,
                        fit=True,
                    )

                    for C in C_OPTIONS:
                        for cw in CW_OPTIONS:
                            for model_name in ("LR", "SVM"):
                                model = _train_model(model_name, C, cw, X_train, y_train)
                                preds = model.predict(X_val)
                                score = f1_score(y_val, preds, average="macro", zero_division=0)
                                total_configs += 1

                                if score > best_score[model_name]:
                                    best_score[model_name] = score
                                    best[model_name] = (vec, encoders, model)
                                    best_params[model_name] = {
                                        "system": system,
                                        "ngram": ngram,
                                        "max_feat": max_feat,
                                        "C": C,
                                        "class_weight": cw,
                                        "product_top_n": top_n,
                                    }

        print(f"    Grid search: {total_configs} configs evaluated")
        for model_name in ("LR", "SVM"):
            if best[model_name] is None:
                continue
            print(f"    Best {model_name}: val_macro_f1={best_score[model_name]:.4f}  "
                  f"params={best_params[model_name]}")

        system_results = {}
        for model_name in ("LR", "SVM"):
            if best[model_name] is None:
                continue
            vec, encoders, model = best[model_name]
            params = best_params[model_name]

            (_, _, X_ho_feat, X_te_feat,
             _, _) = _build_features(
                system, params["product_top_n"],
                params["ngram"], params["max_feat"],
                train_texts, val_texts, holdout_texts, test_texts,
                X_tr_df, X_vl_df, X_ho_df, test_cat_df,
                fit=False, vec=vec, encoders=encoders,
            )

            m_ho = _evaluate_predictions(y_holdout, model.predict(X_ho_feat), label_order)
            m_te = _evaluate_predictions(y_test, model.predict(X_te_feat), label_order)

            system_results[model_name] = {
                "holdout": m_ho,
                "test": m_te,
                "params": params,
                "val_macro_f1": best_score[model_name],
            }

            _save_model(
                {"vectorizer": vec, "encoders": encoders, "model": model, "params": params},
                f"{task_name}_{system}_{model_name}",
            )

            print(f"\n    {model_name} — holdout:")
            print(f"      accuracy={m_ho['accuracy']:.4f}  macro_f1={m_ho['macro_f1']:.4f}  "
                  f"weighted_f1={m_ho['weighted_f1']:.4f}")
            print(f"      macro_p={m_ho['macro_p']:.4f}  macro_r={m_ho['macro_r']:.4f}")
            print(f"    {model_name} — locked test:")
            print(f"      accuracy={m_te['accuracy']:.4f}  macro_f1={m_te['macro_f1']:.4f}  "
                  f"weighted_f1={m_te['weighted_f1']:.4f}")
            print(f"      macro_p={m_te['macro_p']:.4f}  macro_r={m_te['macro_r']:.4f}")

        results[system] = system_results

    maj = _majority_baseline(y_train, y_test, label_order)
    results["majority_baseline"] = maj
    results["batch2_baseline"] = BATCH2_BASELINE[task_name]
    results["batch2_ml"] = BATCH2_ML[task_name]
    results["label_order"] = label_order
    results["train_size"] = len(train_texts)
    results["val_size"] = len(val_texts)
    results["holdout_size"] = len(holdout_texts)
    results["test_size"] = len(test_texts)

    return results

# ---------------------------------------------------------------------------
# Component experiments (C1-C3)
# ---------------------------------------------------------------------------

def _run_component(df, eval_df):
    """Run component classification: C1 project-conditioned, C2 hierarchical, C3 ChromaDB fallback."""
    df = df.copy()
    df["comp_norm"] = df["component"].str.strip().str.lower()
    df = df[df["comp_norm"].str.strip() != ""]

    eval_df = eval_df.copy()
    eval_df["comp_norm"] = eval_df["expected_component_raw"].str.strip().str.lower()

    comp_counts = df["comp_norm"].value_counts()
    print(f"\n  Full dataset: {len(comp_counts)} distinct components (case-normalised)")
    top50 = set(comp_counts.head(50).index)
    coverage = comp_counts.head(50).sum() / len(df)
    print(f"  Top-50 components cover {coverage:.1%} of full dataset")

    df_top50 = df[df["comp_norm"].isin(top50)].copy()
    eval_top50 = eval_df[eval_df["comp_norm"].isin(top50)].copy()
    print(f"  Eval records in top-50: {len(eval_top50)} / {len(eval_df)}")
    print(f"  Eval records outside top-50 (rare): {len(eval_df) - len(eval_top50)}")

    pool = _dedup_pool(df_top50, eval_df)
    print(f"  Pool after dedup (top-50): {len(pool)} rows")

    X_pool_df = pool[["short_description", "source_project", "comp_norm"]]
    y_pool = pool["comp_norm"].tolist()

    X_tr_df, X_vl_df, X_ho_df, y_train, y_val, y_holdout = _three_way_split(
        X_pool_df, y_pool
    )

    train_texts = X_tr_df["short_description"].tolist()
    val_texts = X_vl_df["short_description"].tolist()
    holdout_texts = X_ho_df["short_description"].tolist()
    train_sp = X_tr_df["source_project"].tolist()
    val_sp = X_vl_df["source_project"].tolist()
    holdout_sp = X_ho_df["source_project"].tolist()

    test_texts = eval_df["short_description"].tolist()
    y_test = eval_df["comp_norm"].tolist()
    test_sp = eval_df["source_project"].tolist()

    label_order = sorted(top50)

    print(f"  Train: {len(train_texts)}  Val: {len(val_texts)}  "
          f"Holdout: {len(holdout_texts)}  Test: {len(test_texts)}")

    results = {}
    # =======================================================================
    # C1: Project-conditioned prediction
    # =======================================================================
    print("\n  C1: Project-conditioned prediction (separate model per source_project)")
    c1_results = _run_c1_project_conditioned(
        train_texts, train_sp, y_train,
        val_texts, val_sp, y_val,
        holdout_texts, holdout_sp, y_holdout,
        test_texts, test_sp, y_test,
        label_order,
    )
    results["C1"] = c1_results

    # =======================================================================
    # C2: Hierarchical classification
    # =======================================================================
    print("\n  C2: Hierarchical classification (project -> component)")
    c2_results = _run_c2_hierarchical(
        train_texts, train_sp, y_train,
        val_texts, val_sp, y_val,
        holdout_texts, holdout_sp, y_holdout,
        test_texts, test_sp, y_test,
        label_order,
    )
    results["C2"] = c2_results

    # =======================================================================
    # C3: ChromaDB similarity fallback for rare components
    # =======================================================================
    print("\n  C3: ChromaDB similarity fallback for rare components")
    c3_results = _run_c3_chromadb_fallback(
        train_texts, y_train,
        val_texts, y_val,
        holdout_texts, y_holdout,
        test_texts, y_test,
        label_order, top50,
    )
    results["C3"] = c3_results

    # Baselines
    maj = _majority_baseline(y_train, y_holdout, label_order)
    results["majority_baseline"] = maj
    results["batch2_baseline_exact"] = BATCH2_BASELINE["component_exact"]
    results["batch2_baseline_norm"] = BATCH2_BASELINE["component_norm"]
    results["batch2_ml_top50"] = BATCH2_ML["component_top50"]
    results["batch2_ml_full_exact"] = BATCH2_ML["component_full_exact"]
    results["label_order"] = label_order
    results["top50_classes"] = sorted(top50)
    results["top50_coverage"] = float(coverage)
    results["eval_in_top50"] = len(eval_top50)
    results["eval_outside_top50"] = len(eval_df) - len(eval_top50)
    results["train_size"] = len(train_texts)
    results["val_size"] = len(val_texts)
    results["holdout_size"] = len(holdout_texts)
    results["test_size"] = len(test_texts)

    return results

def _run_c1_project_conditioned(train_texts, train_sp, y_train,
                                val_texts, val_sp, y_val,
                                holdout_texts, holdout_sp, y_holdout,
                                test_texts, test_sp, y_test,
                                label_order):
    """Train a separate model per source_project. Route by source_project at inference."""
    projects = sorted(set(train_sp))
    print(f"    Projects: {projects}")

    proj_counts = Counter(train_sp)
    main_proj = proj_counts.most_common(1)[0][0]
    print(f"    Grid search using project '{main_proj}' ({proj_counts[main_proj]} train samples)")

    main_idx = [i for i, sp in enumerate(train_sp) if sp == main_proj]
    main_texts = [train_texts[i] for i in main_idx]
    main_y = [y_train[i] for i in main_idx]

    if len(main_texts) < 10:
        print(f"    WARNING: Main project has only {len(main_texts)} samples; using full data for grid search")
        main_texts = train_texts
        main_y = y_train
        m_val_texts = val_texts
        m_val_y = y_val
    else:
        m_tr_texts, m_val_texts, m_tr_y, m_val_y = train_test_split(
            main_texts, main_y, test_size=0.2, stratify=main_y, random_state=SEED
        )

    best_global_score = {"LR": -1.0, "SVM": -1.0}
    best_global_params = {"LR": {}, "SVM": {}}

    for ngram in NGRAM_OPTIONS:
        for max_feat in MAX_FEAT_OPTIONS:
            vec = TfidfVectorizer(ngram_range=ngram, max_features=max_feat,
                                  sublinear_tf=True, min_df=2, analyzer="word")
            X_tr = vec.fit_transform(m_tr_texts)
            X_vl = vec.transform(m_val_texts)

            for C in C_OPTIONS:
                for cw in CW_OPTIONS:
                    for model_name in ("LR", "SVM"):
                        model = _train_model(model_name, C, cw, X_tr, m_tr_y)
                        preds = model.predict(X_vl)
                        score = f1_score(m_val_y, preds, average="macro", zero_division=0)
                        if score > best_global_score[model_name]:
                            best_global_score[model_name] = score
                            best_global_params[model_name] = {
                                "ngram": ngram, "max_feat": max_feat,
                                "C": C, "class_weight": cw,
                            }

    print(f"    Best global LR: val_macro_f1={best_global_score['LR']:.4f}  {best_global_params['LR']}")
    print(f"    Best global SVM: val_macro_f1={best_global_score['SVM']:.4f}  {best_global_params['SVM']}")
    # Train per-project models with best hyperparams
    per_project_models = {"LR": {}, "SVM": {}}
    per_project_vecs = {"LR": {}, "SVM": {}}

    for proj in projects:
        idx = [i for i, sp in enumerate(train_sp) if sp == proj]
        proj_texts = [train_texts[i] for i in idx]
        proj_y = [y_train[i] for i in idx]

        unique_classes = set(proj_y)
        if len(unique_classes) < 2 or len(proj_texts) < 5:
            print(f"    WARNING: Project '{proj}' has {len(proj_texts)} samples, {len(unique_classes)} classes — skipping")
            continue

        for model_name in ("LR", "SVM"):
            params = best_global_params[model_name]
            vec = TfidfVectorizer(ngram_range=params["ngram"], max_features=params["max_feat"],
                                  sublinear_tf=True, min_df=2, analyzer="word")
            X_tr = vec.fit_transform(proj_texts)
            model = _train_model(model_name, params["C"], params["class_weight"], X_tr, proj_y)
            per_project_models[model_name][proj] = model
            per_project_vecs[model_name][proj] = vec

    # Evaluate: route by source_project
    def _evaluate_c1(model_name, texts, sps, y_true):
        preds = []
        for text, sp in zip(texts, sps):
            if sp in per_project_models[model_name]:
                vec = per_project_vecs[model_name][sp]
                model = per_project_models[model_name][sp]
                X = vec.transform([text])
                pred = model.predict(X)[0]
            else:
                pred = Counter(y_train).most_common(1)[0][0]
            preds.append(pred)
        return _evaluate_predictions(y_true, preds, label_order)

    print("\n    C1 results:")
    c1_out = {}
    for model_name in ("LR", "SVM"):
        if not per_project_models[model_name]:
            continue
        m_ho = _evaluate_c1(model_name, holdout_texts, holdout_sp, y_holdout)
        m_te = _evaluate_c1(model_name, test_texts, test_sp, y_test)
        c1_out[model_name] = {
            "holdout": m_ho,
            "test": m_te,
            "params": best_global_params[model_name],
            "projects_with_models": list(per_project_models[model_name].keys()),
        }
        print(f"      {model_name} — holdout: accuracy={m_ho['accuracy']:.4f}  macro_f1={m_ho['macro_f1']:.4f}")
        print(f"      {model_name} — locked test: accuracy={m_te['accuracy']:.4f}  macro_f1={m_te['macro_f1']:.4f}")

        _save_model(
            {"per_project_models": per_project_models[model_name],
             "per_project_vecs": per_project_vecs[model_name],
             "params": best_global_params[model_name]},
            f"component_C1_{model_name}",
        )

    return c1_out

def _run_c2_hierarchical(train_texts, train_sp, y_train,
                         val_texts, val_sp, y_val,
                         holdout_texts, holdout_sp, y_holdout,
                         test_texts, test_sp, y_test,
                         label_order):
    """Hierarchical: Stage 1 predict source_project, Stage 2 predict component within project."""
    projects = sorted(set(train_sp))
    print(f"    Projects: {projects}")

    # --- Stage 1: Project classifier ---
    print("    Stage 1: Training project classifier (text -> source_project)")
    proj_label_order = projects

    # Grid search for project classifier
    best_proj = {"LR": None, "SVM": None}
    best_proj_score = {"LR": -1.0, "SVM": -1.0}
    best_proj_params = {"LR": {}, "SVM": {}}

    for ngram in NGRAM_OPTIONS:
        for max_feat in MAX_FEAT_OPTIONS:
            vec = TfidfVectorizer(ngram_range=ngram, max_features=max_feat,
                                  sublinear_tf=True, min_df=2, analyzer="word")
            X_tr = vec.fit_transform(train_texts)
            X_vl = vec.transform(val_texts)

            for C in C_OPTIONS:
                for cw in CW_OPTIONS:
                    for model_name in ("LR", "SVM"):
                        model = _train_model(model_name, C, cw, X_tr, train_sp)
                        preds = model.predict(X_vl)
                        score = f1_score(val_sp, preds, average="macro", zero_division=0)
                        if score > best_proj_score[model_name]:
                            best_proj_score[model_name] = score
                            best_proj[model_name] = vec
                            best_proj_params[model_name] = {
                                "ngram": ngram, "max_feat": max_feat,
                                "C": C, "class_weight": cw,
                            }

    print(f"    Project classifier LR: val_macro_f1={best_proj_score['LR']:.4f}  {best_proj_params['LR']}")
    print(f"    Project classifier SVM: val_macro_f1={best_proj_score['SVM']:.4f}  {best_proj_params['SVM']}")

    # --- Stage 2: Per-project component classifiers ---
    print("    Stage 2: Training per-project component classifiers")
    per_project_models = {"LR": {}, "SVM": {}}
    per_project_vecs = {"LR": {}, "SVM": {}}

    for proj in projects:
        idx = [i for i, sp in enumerate(train_sp) if sp == proj]
        proj_texts = [train_texts[i] for i in idx]
        proj_y = [y_train[i] for i in idx]

        unique_classes = set(proj_y)
        if len(unique_classes) < 2 or len(proj_texts) < 5:
            print(f"    WARNING: Project '{proj}' has {len(proj_texts)} samples, {len(unique_classes)} classes — skipping")
            continue

        for model_name in ("LR", "SVM"):
            params = best_proj_params[model_name]
            vec = TfidfVectorizer(ngram_range=params["ngram"], max_features=params["max_feat"],
                                  sublinear_tf=True, min_df=2, analyzer="word")
            X_tr = vec.fit_transform(proj_texts)
            model = _train_model(model_name, params["C"], params["class_weight"], X_tr, proj_y)
            per_project_models[model_name][proj] = model
            per_project_vecs[model_name][proj] = vec

    # --- Evaluate: predict project, then component ---
    def _evaluate_c2(model_name, texts, sps_true, y_true):
        proj_vec = best_proj[model_name]
        proj_model = None
        # Retrain project model on full train for inference
        params = best_proj_params[model_name]
        proj_model = _train_model(model_name, params["C"], params["class_weight"],
                                   best_proj[model_name].transform(train_texts), train_sp)

        preds = []
        for text, sp_true in zip(texts, sps_true):
            X = proj_vec.transform([text])
            pred_proj = proj_model.predict(X)[0]
            if pred_proj in per_project_models[model_name]:
                comp_vec = per_project_vecs[model_name][pred_proj]
                comp_model = per_project_models[model_name][pred_proj]
                Xc = comp_vec.transform([text])
                pred = comp_model.predict(Xc)[0]
            else:
                pred = Counter(y_train).most_common(1)[0][0]
            preds.append(pred)
        return _evaluate_predictions(y_true, preds, label_order)

    print("\n    C2 results:")
    c2_out = {}
    for model_name in ("LR", "SVM"):
        if not per_project_models[model_name]:
            continue
        m_ho = _evaluate_c2(model_name, holdout_texts, holdout_sp, y_holdout)
        m_te = _evaluate_c2(model_name, test_texts, test_sp, y_test)
        c2_out[model_name] = {
            "holdout": m_ho,
            "test": m_te,
            "params": best_proj_params[model_name],
            "projects_with_models": list(per_project_models[model_name].keys()),
        }
        print(f"      {model_name} — holdout: accuracy={m_ho['accuracy']:.4f}  macro_f1={m_ho['macro_f1']:.4f}")
        print(f"      {model_name} — locked test: accuracy={m_te['accuracy']:.4f}  macro_f1={m_te['macro_f1']:.4f}")

        # Retrain project model on full train for saving
        params_save = best_proj_params[model_name]
        proj_model_save = _train_model(model_name, params_save["C"], params_save["class_weight"],
                                        best_proj[model_name].transform(train_texts), train_sp)

        _save_model(
            {"proj_model": proj_model_save,
             "proj_vec": best_proj[model_name],
             "proj_params": best_proj_params[model_name],
             "per_project_models": per_project_models[model_name],
             "per_project_vecs": per_project_vecs[model_name]},
            f"component_C2_{model_name}",
        )

    return c2_out

def _run_c3_chromadb_fallback(train_texts, y_train,
                              val_texts, y_val,
                              holdout_texts, y_holdout,
                              test_texts, y_test,
                              label_order, top50):
    """ML model for top-50 + ChromaDB similarity fallback for rare/uncertain components."""
    print("    Training ML model on top-50 components")

    best_ml_score = {"LR": -1.0, "SVM": -1.0}
    best_ml_params = {"LR": {}, "SVM": {}}
    best_ml_model = {"LR": None, "SVM": None}
    best_ml_vec = {"LR": None, "SVM": None}

    for ngram in NGRAM_OPTIONS:
        for max_feat in MAX_FEAT_OPTIONS:
            vec = TfidfVectorizer(ngram_range=ngram, max_features=max_feat,
                                  sublinear_tf=True, min_df=2, analyzer="word")
            X_tr = vec.fit_transform(train_texts)
            X_vl = vec.transform(val_texts)

            for C in C_OPTIONS:
                for cw in CW_OPTIONS:
                    for model_name in ("LR", "SVM"):
                        model = _train_model(model_name, C, cw, X_tr, y_train)
                        preds = model.predict(X_vl)
                        score = f1_score(y_val, preds, average="macro", zero_division=0)
                        if score > best_ml_score[model_name]:
                            best_ml_score[model_name] = score
                            best_ml_model[model_name] = model
                            best_ml_vec[model_name] = vec
                            best_ml_params[model_name] = {
                                "ngram": ngram, "max_feat": max_feat,
                                "C": C, "class_weight": cw,
                            }

    print(f"    Best ML LR: val_macro_f1={best_ml_score['LR']:.4f}  {best_ml_params['LR']}")
    print(f"    Best ML SVM: val_macro_f1={best_ml_score['SVM']:.4f}  {best_ml_params['SVM']}")
    # ChromaDB similarity function (read-only, no regeneration)
    def _chromadb_vote(query_text, top_k=5):
        """Return most common component among ChromaDB neighbours."""
        try:
            import sys
            sys.path.insert(0, str(ROOT / "backend"))
            from services.knowledge_base import search_similar_bugs
            neighbours = search_similar_bugs(query_text, top_k=top_k) or []
            comps = [nb.get("component", "").strip().lower() for nb in neighbours if nb.get("component")]
            comps = [c for c in comps if c]
            if not comps:
                return None
            return Counter(comps).most_common(1)[0][0]
        except Exception as exc:
            print(f"      ChromaDB lookup skipped: {exc}")
            return None

    # Determine confidence threshold on validation set
    print("    Determining ChromaDB fallback threshold on validation set")

    def _get_confidence(model_name, model, vec, texts):
        X = vec.transform(texts)
        if model_name == "LR":
            probs = model.predict_proba(X)
            return probs.max(axis=1)
        else:
            dec = model.decision_function(X)
            if dec.ndim == 1:
                return np.abs(dec)
            sorted_dec = np.sort(dec, axis=1)
            return sorted_dec[:, -1] - sorted_dec[:, -2]

    thresholds = [0.1, 0.2, 0.3, 0.4, 0.5]
    best_threshold = 0.3
    best_threshold_score = -1.0

    for model_name in ("LR", "SVM"):
        if best_ml_model[model_name] is None:
            continue
        model = best_ml_model[model_name]
        vec = best_ml_vec[model_name]
        confidences = _get_confidence(model_name, model, vec, val_texts)
        ml_preds = model.predict(vec.transform(val_texts))

        for thresh in thresholds:
            hybrid_preds = []
            for i, conf in enumerate(confidences):
                if conf < thresh:
                    cb = _chromadb_vote(val_texts[i])
                    if cb is not None and cb in label_order:
                        hybrid_preds.append(cb)
                    else:
                        hybrid_preds.append(ml_preds[i])
                else:
                    hybrid_preds.append(ml_preds[i])
            score = f1_score(y_val, hybrid_preds, average="macro", zero_division=0)
            if score > best_threshold_score:
                best_threshold_score = score
                best_threshold = thresh

    print(f"    Best ChromaDB fallback threshold: {best_threshold} (val macro_f1={best_threshold_score:.4f})")
    # Evaluate on holdout and test
    def _evaluate_c3(model_name, texts, y_true):
        model = best_ml_model[model_name]
        vec = best_ml_vec[model_name]
        confidences = _get_confidence(model_name, model, vec, texts)
        ml_preds = model.predict(vec.transform(texts))

        preds = []
        chromadb_used = 0
        for i, conf in enumerate(confidences):
            if conf < best_threshold:
                cb = _chromadb_vote(texts[i])
                if cb is not None and cb in label_order:
                    preds.append(cb)
                    chromadb_used += 1
                else:
                    preds.append(ml_preds[i])
            else:
                preds.append(ml_preds[i])

        print(f"      ChromaDB fallback used for {chromadb_used}/{len(texts)} records")
        return _evaluate_predictions(y_true, preds, label_order)

    print("\n    C3 results:")
    c3_out = {}
    for model_name in ("LR", "SVM"):
        if best_ml_model[model_name] is None:
            continue
        m_ho = _evaluate_c3(model_name, holdout_texts, y_holdout)
        m_te = _evaluate_c3(model_name, test_texts, y_test)
        c3_out[model_name] = {
            "holdout": m_ho,
            "test": m_te,
            "params": best_ml_params[model_name],
            "chromadb_threshold": best_threshold,
        }
        print(f"      {model_name} — holdout: accuracy={m_ho['accuracy']:.4f}  macro_f1={m_ho['macro_f1']:.4f}")
        print(f"      {model_name} — locked test: accuracy={m_te['accuracy']:.4f}  macro_f1={m_te['macro_f1']:.4f}")

        _save_model(
            {"model": best_ml_model[model_name],
             "vectorizer": best_ml_vec[model_name],
             "params": best_ml_params[model_name],
             "threshold": best_threshold},
            f"component_C3_{model_name}",
        )

    return c3_out

# ---------------------------------------------------------------------------
# JSON serialization helper
# ---------------------------------------------------------------------------

def _convert_for_json(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, dict):
        return {k: _convert_for_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_convert_for_json(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_convert_for_json(v) for v in obj)
    return obj


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("Loading datasets...")
    df, eval_df = _load_data()
    print(f"  Full dataset: {len(df)} rows")
    print(f"  Eval set:     {len(eval_df)} rows")

    all_results = {
        "experiment": "M2.5 Context-Aware Classification",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "seed": SEED,
    }

    # --- Severity ---
    print("\n" + "=" * 70)
    print("TASK: SEVERITY CLASSIFICATION (context-aware: text + categorical)")
    print("=" * 70)
    sev_results = _run_severity_priority(df, eval_df, "severity")
    all_results["severity"] = sev_results

    # --- Priority ---
    print("\n" + "=" * 70)
    print("TASK: PRIORITY CLASSIFICATION (context-aware: text + categorical)")
    print("=" * 70)
    pri_results = _run_severity_priority(df, eval_df, "priority")
    all_results["priority"] = pri_results

    # --- Component ---
    print("\n" + "=" * 70)
    print("TASK: COMPONENT CLASSIFICATION (context-aware: C1-C3)")
    print("=" * 70)
    comp_results = _run_component(df, eval_df)
    all_results["component"] = comp_results

    # --- Save results ---
    results_path = OUT_DIR / "results_context_aware.json"
    with open(results_path, "w") as f:
        json.dump(_convert_for_json(all_results), f, indent=2, default=_convert_for_json)
    print(f"\nResults saved to {results_path}")

    # --- Summary ---
    print("\n" + "=" * 70)
    print("SUMMARY — CONTEXT-AWARE EXPERIMENT RESULTS")
    print("=" * 70)

    for task_name, task_results in [("Severity", sev_results), ("Priority", pri_results)]:
        print(f"\n  {task_name}:")
        b2_ml = task_results.get("batch2_ml", {})
        for system in ("S1", "S2", "S3", "S4"):
            if system not in task_results:
                continue
            for model_name in ("LR", "SVM"):
                if model_name not in task_results[system]:
                    continue
                test_acc = task_results[system][model_name]["test"]["accuracy"]
                ho_acc = task_results[system][model_name]["holdout"]["accuracy"]
                b2_acc = b2_ml.get(model_name, 0.0)
                delta = test_acc - b2_acc
                sign = "+" if delta >= 0 else ""
                print(f"    {system}/{model_name}: test={test_acc:.4f}  holdout={ho_acc:.4f}  "
                      f"({sign}{delta:.4f} vs Batch2 ML {b2_acc:.4f})")
        maj = task_results.get("majority_baseline", {})
        print(f"    Majority baseline: test_accuracy={maj.get('accuracy', 0):.4f}")
        b2 = task_results.get("batch2_baseline", {})
        print(f"    Batch 2 rule-based: accuracy={b2.get('accuracy', 'N/A')}")

    print(f"\n  Component:")
    c1 = comp_results.get("C1", {})
    c2 = comp_results.get("C2", {})
    c3 = comp_results.get("C3", {})
    b2_top50 = comp_results.get("batch2_ml_top50", {})
    b2_full = comp_results.get("batch2_ml_full_exact", {})
    for model_name in ("LR", "SVM"):
        if model_name in c1:
            t = c1[model_name]["test"]["accuracy"]
            print(f"    C1/{model_name} (project-conditioned): test_exact={t:.4f}")
        if model_name in c2:
            t = c2[model_name]["test"]["accuracy"]
            print(f"    C2/{model_name} (hierarchical): test_exact={t:.4f}")
        if model_name in c3:
            t = c3[model_name]["test"]["accuracy"]
            print(f"    C3/{model_name} (ChromaDB fallback): test_exact={t:.4f}")
    print(f"    Batch 2 ML top-50: LR={b2_top50.get('LR', 'N/A')}  SVM={b2_top50.get('SVM', 'N/A')}")
    print(f"    Batch 2 ML full exact: LR={b2_full.get('LR', 'N/A')}  SVM={b2_full.get('SVM', 'N/A')}")
    print(f"    Batch 2 rule-based exact: {comp_results.get('batch2_baseline_exact', {}).get('accuracy', 'N/A')}")

    print("\n80% target check:")
    for task_name, task_results in [("Severity", sev_results), ("Priority", pri_results)]:
        for system in ("S1", "S2", "S3", "S4"):
            if system not in task_results:
                continue
            for model_name in ("LR", "SVM"):
                if model_name not in task_results[system]:
                    continue
                test_acc = task_results[system][model_name]["test"]["accuracy"]
                ho_acc = task_results[system][model_name]["holdout"]["accuracy"]
                status = "PASS" if test_acc >= 0.80 or ho_acc >= 0.80 else "FAIL"
                print(f"  {task_name} {system}/{model_name}: test={test_acc:.4f}  holdout={ho_acc:.4f}  [{status}]")

    for model_name in ("LR", "SVM"):
        if model_name in c1:
            t = c1[model_name]["test"]["accuracy"]
            print(f"  Component C1/{model_name}: test_exact={t:.4f}  [{'PASS' if t >= 0.80 else 'FAIL'}]")
        if model_name in c2:
            t = c2[model_name]["test"]["accuracy"]
            print(f"  Component C2/{model_name}: test_exact={t:.4f}  [{'PASS' if t >= 0.80 else 'FAIL'}]")
        if model_name in c3:
            t = c3[model_name]["test"]["accuracy"]
            print(f"  Component C3/{model_name}: test_exact={t:.4f}  [{'PASS' if t >= 0.80 else 'FAIL'}]")

    return all_results


if __name__ == "__main__":
    main()