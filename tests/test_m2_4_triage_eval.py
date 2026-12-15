"""Milestone 2.4 Stage A - Baseline evaluation for the Triage Agent.

Uses data/processed/m2_4_eval_set.csv (created with seed 42). Does not modify
the agent. Metrics are implemented with the standard library only.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict, Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import pytest

from backend.services.schemas import TriageRequest
from backend.services.triage_agent import TriageAgent, SEVERITY_LABEL_MAP

pytestmark = pytest.mark.database

EVAL_PATH = ROOT / "data" / "processed" / "m2_4_eval_set.csv"
MISCLASS_PATH = ROOT / "data" / "processed" / "m2_4_triage_misclassified.csv"


def _normalize_severity(raw):
    if pd.isna(raw):
        return None
    return SEVERITY_LABEL_MAP.get(str(raw).strip().lower())


def _normalize_component(raw):
    if pd.isna(raw):
        return None
    s = str(raw).strip()
    return s if s else None


def _normalize_priority(raw):
    if pd.isna(raw):
        return None
    s = str(raw).strip().upper()
    return s if s in {"P1", "P2", "P3", "P4", "P5"} else None


def _metrics(y_true, y_pred):
    labels = sorted(set(y_true) | set(y_pred))
    # per-class
    per = {}
    for lab in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        per[lab] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    # confusion matrix
    cm = {t: {p: 0 for p in labels} for t in labels}
    for t, p in zip(y_true, y_pred):
        cm[t][p] += 1
    acc = sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true) if y_true else 0.0
    return acc, per, cm, labels


@pytest.fixture(scope="module")
def agent():
    return TriageAgent()


@pytest.fixture(scope="module")
def eval_df():
    return pd.read_csv(EVAL_PATH)


def test_triage_baseline(eval_df, agent, capsys):
    df = eval_df.copy()

    # --- Severity ---
    sev_rows = df[df["expected_severity_raw"].notna()].copy()
    sev_true, sev_pred, sev_conf = [], [], []
    sev_mis = []
    for _, row in sev_rows.iterrows():
        exp = _normalize_severity(row["expected_severity_raw"])
        if exp is None:
            continue
        req = TriageRequest(
            title=str(row["short_description"]),
            description=str(row["short_description"]),
            component=row["expected_component_raw"] if pd.notna(row["expected_component_raw"]) else None,
        )
        res = agent.triage(req)
        pred = res.predicted_severity
        sev_true.append(exp)
        sev_pred.append(pred)
        sev_conf.append(res.confidence_scores.severity)
        if pred != exp:
            sev_mis.append({
                "bug_id": row["bug_id"],
                "expected": exp,
                "predicted": pred,
                "confidence": res.confidence_scores.severity,
                "source_project": row["source_project"],
            })

    sev_acc, sev_per, sev_cm, sev_labels = _metrics(sev_true, sev_pred)

    # --- Priority ---
    pri_rows = df[df["expected_priority_raw"].notna()].copy()
    pri_true, pri_pred, pri_conf = [], [], []
    for _, row in pri_rows.iterrows():
        exp = _normalize_priority(row["expected_priority_raw"])
        if exp is None:
            continue
        req = TriageRequest(
            title=str(row["short_description"]),
            description=str(row["short_description"]),
        )
        res = agent.triage(req)
        pri_true.append(exp)
        pri_pred.append(res.predicted_priority)
        pri_conf.append(res.confidence_scores.priority)

    pri_acc, pri_per, pri_cm, pri_labels = _metrics(pri_true, pri_pred)

    # --- Component exact + normalized ---
    comp_rows = df[df["expected_component_raw"].notna()].copy()
    comp_exact_true, comp_exact_pred = [], []
    comp_norm_true, comp_norm_pred = [], []
    for _, row in comp_rows.iterrows():
        exp = _normalize_component(row["expected_component_raw"])
        if exp is None:
            continue
        req = TriageRequest(
            title=str(row["short_description"]),
            description=str(row["short_description"]),
        )
        res = agent.triage(req)
        pred = res.affected_component
        comp_exact_true.append(exp)
        comp_exact_pred.append(pred)
        comp_norm_true.append(exp.lower())
        comp_norm_pred.append(str(pred).lower())

    comp_exact_acc = sum(1 for t, p in zip(comp_exact_true, comp_exact_pred) if t == p) / len(comp_exact_true) if comp_exact_true else 0.0
    comp_norm_acc = sum(1 for t, p in zip(comp_norm_true, comp_norm_pred) if t == p) / len(comp_norm_true) if comp_norm_true else 0.0

    # --- Save misclassified (severity) ---
    if sev_mis:
        with open(MISCLASS_PATH, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["bug_id", "expected", "predicted", "confidence", "source_project"])
            w.writeheader()
            w.writerows(sev_mis)

    # --- Report ---
    print("\n========== M2.4 TRIAGE BASELINE ==========")
    print(f"Severity: n={len(sev_true)} accuracy={sev_acc:.4f} mean_conf={sum(sev_conf)/len(sev_conf):.4f}")
    print("Per-class (severity):")
    for lab in sev_labels:
        m = sev_per[lab]
        print(f"  {lab}: P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} support={m['support']}")
    print("Confusion matrix (severity) rows=true cols=pred:")
    print("  " + " ".join(f"{l[:6]:>6}" for l in sev_labels))
    for t in sev_labels:
        print("  " + " ".join(f"{sev_cm[t][p]:>6}" for p in sev_labels))

    print(f"\nPriority: n={len(pri_true)} accuracy={pri_acc:.4f} mean_conf={sum(pri_conf)/len(pri_conf):.4f}")
    print("Per-class (priority):")
    for lab in pri_labels:
        m = pri_per[lab]
        print(f"  {lab}: P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} support={m['support']}")
    print("Confusion matrix (priority) rows=true cols=pred:")
    print("  " + " ".join(f"{l:>4}" for l in pri_labels))
    for t in pri_labels:
        print("  " + " ".join(f"{pri_cm[t][p]:>4}" for p in pri_labels))

    print(f"\nComponent exact-match accuracy: {comp_exact_acc:.4f} (n={len(comp_exact_true)})")
    print(f"Component normalized-match accuracy: {comp_norm_acc:.4f} (n={len(comp_norm_true)})")
    print(f"Severity misclassified: {len(sev_mis)}")
    print("=========================================\n")

    # Sanity assertions (not accuracy thresholds)
    assert len(sev_true) > 0
    assert len(pri_true) > 0
    assert len(comp_exact_true) > 0
    assert 0.0 <= sev_acc <= 1.0
    assert 0.0 <= pri_acc <= 1.0
    assert 0.0 <= comp_exact_acc <= 1.0