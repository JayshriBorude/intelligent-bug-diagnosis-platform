"""M2.5 analysis script — read-only, no modifications to any service or dataset."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd
from collections import Counter

from backend.services.triage_agent import (
    SEVERITY_KEYWORDS, PRIORITY_KEYWORDS, COMPONENT_HINTS,
    SEVERITY_LABEL_MAP, VALID_PRIORITIES,
)

df_full = pd.read_csv(ROOT / "data/processed/bugs_final.csv").fillna("")
df_eval = pd.read_csv(ROOT / "data/processed/m2_4_eval_set.csv").fillna("")
df_mis  = pd.read_csv(ROOT / "data/processed/m2_4_triage_misclassified.csv").fillna("")

# -----------------------------------------------------------------------
# 1. Full dataset class distributions
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("1. FULL DATASET CLASS DISTRIBUTIONS (n=21,500)")
print("="*70)
print("\nSeverity:")
print(df_full["severity"].value_counts().to_string())
print("\nPriority:")
print(df_full["priority"].value_counts().to_string())
print("\nSource project:")
print(df_full["source_project"].value_counts().to_string())
print("\nDescription length (chars):")
df_full["desc_len"] = df_full["short_description"].str.len()
print(df_full["desc_len"].describe().round(1).to_string())

# -----------------------------------------------------------------------
# 2. Severity label mapping — what the classifier sees
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("2. SEVERITY LABEL MAPPING — mapped class distribution")
print("="*70)
df_full["sev_mapped"] = df_full["severity"].str.lower().map(SEVERITY_LABEL_MAP)
print(df_full["sev_mapped"].value_counts().to_string())
print(f"Unmapped (None): {df_full['sev_mapped'].isna().sum()}")

# -----------------------------------------------------------------------
# 3. Priority distribution — valid P1-P5 only
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("3. PRIORITY DISTRIBUTION — valid P1-P5 only")
print("="*70)
df_full["pri_upper"] = df_full["priority"].str.strip().str.upper()
valid_pri = df_full[df_full["pri_upper"].isin(VALID_PRIORITIES)]
print(valid_pri["pri_upper"].value_counts().to_string())
print(f"Total valid priority rows: {len(valid_pri)}")
print(f"Missing/invalid priority rows: {len(df_full) - len(valid_pri)}")

# -----------------------------------------------------------------------
# 4. Severity misclassification breakdown
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("4. SEVERITY MISCLASSIFICATION BREAKDOWN (Batch 2, n=52 errors)")
print("="*70)
error_pairs = Counter(zip(df_mis["expected"], df_mis["predicted"]))
print("(expected → predicted) : count")
for (exp, pred), cnt in sorted(error_pairs.items(), key=lambda x: -x[1]):
    print(f"  {exp:8s} → {pred:8s} : {cnt}")

# -----------------------------------------------------------------------
# 5. Severity: why Medium bugs are predicted as High
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("5. MEDIUM→HIGH MISCLASSIFICATIONS — keyword analysis")
print("="*70)
med_high = df_mis[(df_mis["expected"]=="Medium") & (df_mis["predicted"]=="High")]
print(f"Count: {len(med_high)}")
for _, row in med_high.iterrows():
    match_row = df_eval[df_eval["bug_id"].astype(str) == str(row["bug_id"])]
    if match_row.empty:
        continue
    desc = str(match_row.iloc[0]["short_description"]).lower()
    high_hits = [kw for kw in SEVERITY_KEYWORDS["High"] if kw in desc]
    print(f"  [{row['bug_id']}] {str(match_row.iloc[0]['short_description'])[:65]}")
    print(f"    High_kw_hits: {high_hits[:6]}")

# -----------------------------------------------------------------------
# 6. Severity: why Low bugs are misclassified
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("6. LOW SEVERITY MISCLASSIFICATIONS — keyword analysis")
print("="*70)
low_errors = df_mis[df_mis["expected"]=="Low"]
print(f"Count: {len(low_errors)}")
for _, row in low_errors.iterrows():
    match_row = df_eval[df_eval["bug_id"].astype(str) == str(row["bug_id"])]
    if match_row.empty:
        continue
    desc = str(match_row.iloc[0]["short_description"]).lower()
    pred = row["predicted"]
    pred_hits = [kw for kw in SEVERITY_KEYWORDS.get(pred, set()) if kw in desc]
    low_hits  = [kw for kw in SEVERITY_KEYWORDS["Low"] if kw in desc]
    print(f"  [{row['bug_id']}] exp=Low pred={pred}")
    print(f"    desc: {str(match_row.iloc[0]['short_description'])[:65]}")
    print(f"    Low_hits={low_hits}  {pred}_hits={pred_hits[:5]}")

# -----------------------------------------------------------------------
# 7. Severity: Critical misclassifications
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("7. CRITICAL SEVERITY MISCLASSIFICATIONS")
print("="*70)
crit_errors = df_mis[df_mis["expected"]=="Critical"]
for _, row in crit_errors.iterrows():
    match_row = df_eval[df_eval["bug_id"].astype(str) == str(row["bug_id"])]
    if match_row.empty:
        continue
    desc = str(match_row.iloc[0]["short_description"]).lower()
    pred = row["predicted"]
    crit_hits = [kw for kw in SEVERITY_KEYWORDS["Critical"] if kw in desc]
    pred_hits = [kw for kw in SEVERITY_KEYWORDS.get(pred, set()) if kw in desc]
    print(f"  [{row['bug_id']}] exp=Critical pred={pred}")
    print(f"    desc: {str(match_row.iloc[0]['short_description'])[:70]}")
    print(f"    Critical_hits={crit_hits}  {pred}_hits={pred_hits[:5]}")

# -----------------------------------------------------------------------
# 8. Priority: all misclassifications with keyword trace
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("8. PRIORITY MISCLASSIFICATIONS — keyword trace (Batch 2 eval)")
print("="*70)
pri_rows = df_eval[df_eval["expected_priority_raw"].str.strip().str.upper().isin(VALID_PRIORITIES)].copy()
pri_errors_list = []
for _, row in pri_rows.iterrows():
    exp = str(row["expected_priority_raw"]).strip().upper()
    desc = str(row["short_description"]).lower()
    hits = {lbl: [kw for kw in kws if kw in desc] for lbl, kws in PRIORITY_KEYWORDS.items()}
    best = max(hits, key=lambda l: len(hits[l]))
    best_count = len(hits[best])
    if best_count == 0:
        pred_rule = "FALLBACK"
    else:
        pred_rule = best
    if pred_rule != exp:
        pri_errors_list.append({
            "bug_id": row["bug_id"], "expected": exp, "rule_pred": pred_rule,
            "rule_hits": hits.get(pred_rule, [])[:4],
            "desc": str(row["short_description"])[:70],
            "source": row["source_project"],
        })

print(f"Rule-based priority errors: {len(pri_errors_list)}")
by_pair = Counter((e["expected"], e["rule_pred"]) for e in pri_errors_list)
print("Error pairs (expected → rule_pred):")
for (exp, pred), cnt in sorted(by_pair.items(), key=lambda x: -x[1]):
    print(f"  {exp} → {pred}: {cnt}")
print("\nDetailed examples (first 15):")
for e in pri_errors_list[:15]:
    print(f"  [{e['bug_id']}] exp={e['expected']} rule={e['rule_pred']} hits={e['rule_hits']}")
    print(f"    {e['desc']}")

# -----------------------------------------------------------------------
# 9. Component: what the eval set expects vs what we can match
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("9. COMPONENT LABEL ANALYSIS — eval set")
print("="*70)
comp_labels = df_eval["expected_component_raw"].value_counts()
print("Expected component distribution (eval set):")
print(comp_labels.to_string())
print(f"\nDistinct component labels in eval set: {len(comp_labels)}")
print(f"Component labels in COMPONENT_HINTS values: {sorted(set(COMPONENT_HINTS.values()))}")

# -----------------------------------------------------------------------
# 10. Component: full dataset — how many distinct components
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("10. COMPONENT LABEL ANALYSIS — full dataset")
print("="*70)
comp_full = df_full["component"].value_counts()
print(f"Distinct components in full dataset: {len(comp_full)}")
print("Top 40 components:")
print(comp_full.head(40).to_string())

# -----------------------------------------------------------------------
# 11. ML feasibility — class counts for stratified split
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("11. ML FEASIBILITY — class counts after label mapping")
print("="*70)
df_ml = df_full.copy()
df_ml["sev_label"] = df_ml["severity"].str.lower().map(SEVERITY_LABEL_MAP)
df_ml["pri_label"] = df_ml["priority"].str.strip().str.upper()
df_ml["pri_label"] = df_ml["pri_label"].where(df_ml["pri_label"].isin(VALID_PRIORITIES), None)

sev_counts = df_ml["sev_label"].value_counts().dropna()
pri_counts = df_ml["pri_label"].value_counts().dropna()

print("\nSeverity class counts (mapped):")
print(sev_counts.to_string())
print(f"Total usable for severity: {sev_counts.sum()}")

print("\nPriority class counts (valid P1-P5):")
print(pri_counts.to_string())
print(f"Total usable for priority: {pri_counts.sum()}")

# Minimum class size for stratified 70/15/15 split
print("\nMinimum class size for stratified 70/15/15 split:")
for label, cnt in sev_counts.items():
    train = int(cnt * 0.70)
    val   = int(cnt * 0.15)
    test  = cnt - train - val
    print(f"  Severity {label}: total={cnt} train={train} val={val} test={test}")
for label, cnt in pri_counts.items():
    train = int(cnt * 0.70)
    val   = int(cnt * 0.15)
    test  = cnt - train - val
    print(f"  Priority {label}: total={cnt} train={train} val={val} test={test}")

# -----------------------------------------------------------------------
# 12. Duplicate description check
# -----------------------------------------------------------------------
print("\n" + "="*70)
print("12. DUPLICATE DESCRIPTION CHECK")
print("="*70)
dup_count = df_full["short_description"].duplicated().sum()
print(f"Exact duplicate descriptions: {dup_count} / {len(df_full)}")
eval_descs = set(df_eval["short_description"].str.strip().str.lower())
full_descs = df_full["short_description"].str.strip().str.lower()
overlap = full_descs.isin(eval_descs).sum()
print(f"Eval set descriptions found in full dataset: {overlap}")

print("\nAnalysis complete.")
