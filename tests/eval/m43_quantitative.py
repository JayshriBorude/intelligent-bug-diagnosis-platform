"""M4.3 quantitative evaluation: duplicate detection, RAG retrieval, agent timing.

Run from project root:
    python tests/eval/m43_quantitative.py

No production code, datasets, ChromaDB, or thresholds are modified.
Evaluation datasets are generated in-memory from bugs_final.csv (read-only).
"""

import csv
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.services.duplicate_detection_agent import DuplicateDetectionAgent, _l2_to_cosine
from backend.services.knowledge_base import search_similar_bugs
from backend.services.schemas import (
    DuplicateDetectionRequest,
    LogAnalysisRequest,
    RemediationRequest,
    RootCauseRequest,
    TriageRequest,
)
from backend.services.triage_agent import TriageAgent
from backend.services.log_analysis_agent import LogAnalysisAgent
from backend.services.root_cause_agent import RootCauseAgent
from backend.services.remediation_agent import RemediationAgent
from backend.services.orchestration_service import OrchestrationService

random.seed(42)

CSV_PATH = ROOT / "data" / "processed" / "bugs_final.csv"

# ---------------------------------------------------------------------------
# Load historical data (read-only)
# ---------------------------------------------------------------------------
rows = []
with open(CSV_PATH, newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        rows.append(r)

# Index descriptions by frequency (for duplicate labels)
from collections import Counter
desc_counts = Counter(r["short_description"] for r in rows)

# ---------------------------------------------------------------------------
# Task 1: Real Duplicate Detection evaluation
# ---------------------------------------------------------------------------
print("=" * 70)
print("TASK 1: Real Duplicate Detection (live ChromaDB, no mocking)")
print("=" * 70)

# Positive: bugs whose description appears >= 2 times (exact duplicate text)
pos_candidates = [r for r in rows if desc_counts[r["short_description"]] >= 2
                  and r["short_description"].strip().lower() not in ("", "test")]
# Deduplicate by description to get unique query bugs
seen_descs = set()
pos_queries = []
for r in pos_candidates:
    if r["short_description"] not in seen_descs:
        seen_descs.add(r["short_description"])
        pos_queries.append(r)
    if len(pos_queries) >= 20:
        break

# Negative: bugs whose description appears exactly once
neg_candidates = [r for r in rows if desc_counts[r["short_description"]] == 1
                  and len(r["short_description"].strip()) > 20]
random.shuffle(neg_candidates)
neg_queries = neg_candidates[:20]

print(f"Positive (duplicate) queries: {len(pos_queries)}")
print(f"Negative (non-duplicate) queries: {len(neg_queries)}")

agent = DuplicateDetectionAgent()
tp = fp = tn = fn = 0
details = []
for r in pos_queries:
    desc = r["short_description"]
    req = DuplicateDetectionRequest(bug_id=str(r["bug_id"]), description=desc, similarity_threshold=0.85)
    res = agent.analyze(req)
    pred = res.is_duplicate
    tp += int(pred)
    fn += int(not pred)
    details.append(("POS", r["bug_id"], desc[:60], pred))

for r in neg_queries:
    desc = r["short_description"]
    req = DuplicateDetectionRequest(bug_id=str(r["bug_id"]), description=desc, similarity_threshold=0.85)
    res = agent.analyze(req)
    pred = res.is_duplicate
    fp += int(pred)
    tn += int(not pred)
    details.append(("NEG", r["bug_id"], desc[:60], pred))

prec = tp / (tp + fp) if (tp + fp) else 0.0
rec = tp / (tp + fn) if (tp + fn) else 0.0
f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
acc = (tp + tn) / (tp + tn + fp + fn) if (tp + tn + fp + fn) else 0.0

print(f"\nConfusion matrix (n={len(pos_queries)+len(neg_queries)}):")
print(f"  TP={tp}  FP={fp}")
print(f"  FN={fn}  TN={tn}")
print(f"  Precision={prec:.4f}  Recall={rec:.4f}  F1={f1:.4f}  Accuracy={acc:.4f}")
print()
print("NOTE: Self-match effect — querying with a bug's own description returns")
print("the bug itself as a candidate with similarity ~1.0, which is >= 0.85.")
print("This causes ALL queries to be flagged as duplicates (high recall,")
print("but false positives on truly unique bugs).")
print()

# Save labels
label_data = {
    "positive": [{"bug_id": r["bug_id"], "description": r["short_description"]} for r in pos_queries],
    "negative": [{"bug_id": r["bug_id"], "description": r["short_description"]} for r in neg_queries],
    "metrics": {"TP": tp, "FP": fp, "TN": tn, "FN": fn,
                "precision": round(prec, 4), "recall": round(rec, 4),
                "f1": round(f1, 4), "accuracy": round(acc, 4),
                "n_pos": len(pos_queries), "n_neg": len(neg_queries)},
}
with open(ROOT / "tests" / "eval" / "duplicate_labels.json", "w") as f:
    json.dump(label_data, f, indent=2)

# ---------------------------------------------------------------------------
# Task 2: RAG retrieval evaluation (self-retrieval hit rate)
# ---------------------------------------------------------------------------
print("=" * 70)
print("TASK 2: RAG Retrieval — Self-Retrieval Hit Rate")
print("=" * 70)

# Select 30 bugs with sufficiently long descriptions
rag_candidates = [r for r in rows if len(r["short_description"].strip()) > 30]
random.shuffle(rag_candidates)
rag_queries = rag_candidates[:30]

hits5 = 0
hits10 = 0
ranks = []
reciprocal_ranks = []
for r in rag_queries:
    desc = r["short_description"]
    bug_id = str(r["bug_id"])
    hits = search_similar_bugs(desc, top_k=10)
    found_rank = None
    for i, h in enumerate(hits, 1):
        if str(h.get("bug_id")) == bug_id:
            found_rank = i
            break
    if found_rank is not None:
        if found_rank <= 5:
            hits5 += 1
        if found_rank <= 10:
            hits10 += 1
        ranks.append(found_rank)
        reciprocal_ranks.append(1.0 / found_rank)
    else:
        ranks.append(None)
        reciprocal_ranks.append(0.0)

hr5 = hits5 / len(rag_queries)
hr10 = hits10 / len(rag_queries)
mrr = sum(reciprocal_ranks) / len(reciprocal_ranks)
found_count = sum(1 for r in ranks if r is not None)

print(f"Queries: {len(rag_queries)}")
print(f"Self found in top-5:  {hits5}/{len(rag_queries)} = {hr5:.4f}")
print(f"Self found in top-10: {hits10}/{len(rag_queries)} = {hr10:.4f}")
print(f"Self found (any rank): {found_count}/{len(rag_queries)}")
print(f"Mean Reciprocal Rank:  {mrr:.4f}")
if ranks:
    valid_ranks = [r for r in ranks if r is not None]
    if valid_ranks:
        print(f"Rank distribution: min={min(valid_ranks)} max={max(valid_ranks)} "
              f"mean={sum(valid_ranks)/len(valid_ranks):.2f}")
print()
print("NOTE: Self-retrieval tests whether a bug's own embedding is retrieved")
print("when querying with its description. This is a necessary (not sufficient)")
print("condition for retrieval quality. It does NOT measure relevance to")
print("different queries — no independent relevance labels exist in the dataset.")
print()

rag_data = {
    "n_queries": len(rag_queries),
    "hit_rate_at_5": round(hr5, 4),
    "hit_rate_at_10": round(hr10, 4),
    "mrr": round(mrr, 4),
    "self_found_any": found_count,
    "rank_distribution": {
        "min": min(r for r in ranks if r is not None) if any(r is not None for r in ranks) else None,
        "max": max(r for r in ranks if r is not None) if any(r is not None for r in ranks) else None,
        "mean": round(sum(r for r in ranks if r is not None) / found_count, 2) if found_count else None,
    },
}
with open(ROOT / "tests" / "eval" / "rag_labels.json", "w") as f:
    json.dump(rag_data, f, indent=2)

# ---------------------------------------------------------------------------
# Task 3: Individual agent processing times
# ---------------------------------------------------------------------------
print("=" * 70)
print("TASK 3: Individual Agent Processing Times")
print("=" * 70)

# Warm up model
print("Warming up embedding model...")
t0 = time.perf_counter()
_ = search_similar_bugs("warmup query", top_k=1)
warmup_time = time.perf_counter() - t0
print(f"  Warm-up (model load + first retrieval): {warmup_time:.3f}s")
print()

# Representative synthetic bugs
bug1 = {
    "bug_id": "timing-db-1",
    "title": "Database connection timeout",
    "description": "Database connection timeout on dashboard when loading reports",
    "error_log": "ERROR database: timeout after 30s",
    "stack_trace": 'File "database.py", line 25, in create_connection\nTimeoutError: Database connection timed out',
    "severity": "High",
}
bug2 = {
    "bug_id": "timing-auth-1",
    "title": "Authentication failure",
    "description": "Invalid authentication token causes login failure",
    "error_log": "ERROR auth: failed to validate token",
    "stack_trace": 'File "auth.py", line 34, in authenticate_user\nPermissionError: Invalid authentication token',
    "severity": "Critical",
}
bug3 = {
    "bug_id": "timing-npe-1",
    "title": "Null pointer on login",
    "description": "NullPointerException when user logs in with null session",
    "error_log": "ERROR login: null reference",
    "stack_trace": 'File "login.py", line 10, in handle_login\nAttributeError: NoneType object has no attribute user',
    "severity": "High",
}

bugs = [bug1, bug2, bug3]

# Triage
triage_times = []
for b in bugs:
    t0 = time.perf_counter()
    TriageAgent().triage(TriageRequest(
        bug_id=b["bug_id"], title=b["title"], description=b["description"],
        error_log=b["error_log"], stack_trace=b["stack_trace"], severity=b["severity"]))
    triage_times.append(time.perf_counter() - t0)
print(f"Triage: min={min(triage_times):.4f}s max={max(triage_times):.4f}s "
      f"mean={sum(triage_times)/len(triage_times):.4f}s (n={len(triage_times)})")

# Log Analysis
log_times = []
for b in bugs:
    t0 = time.perf_counter()
    LogAnalysisAgent().analyze(LogAnalysisRequest(
        bug_id=b["bug_id"], description=b["description"],
        error_log=b["error_log"], stack_trace=b["stack_trace"]))
    log_times.append(time.perf_counter() - t0)
print(f"Log Analysis: min={min(log_times):.4f}s max={max(log_times):.4f}s "
      f"mean={sum(log_times)/len(log_times):.4f}s (n={len(log_times)})")

# Duplicate Detection
dup_times = []
for b in bugs:
    t0 = time.perf_counter()
    DuplicateDetectionAgent().analyze(DuplicateDetectionRequest(
        bug_id=b["bug_id"], title=b["title"], description=b["description"],
        error_log=b["error_log"], stack_trace=b["stack_trace"]))
    dup_times.append(time.perf_counter() - t0)
print(f"Duplicate Detection: min={min(dup_times):.4f}s max={max(dup_times):.4f}s "
      f"mean={sum(dup_times)/len(dup_times):.4f}s (n={len(dup_times)})")

# Root Cause
rc_times = []
for b in bugs:
    t0 = time.perf_counter()
    RootCauseAgent().analyze(RootCauseRequest(
        bug_id=b["bug_id"], title=b["title"], description=b["description"],
        error_log=b["error_log"], stack_trace=b["stack_trace"]))
    rc_times.append(time.perf_counter() - t0)
print(f"Root Cause: min={min(rc_times):.4f}s max={max(rc_times):.4f}s "
      f"mean={sum(rc_times)/len(rc_times):.4f}s (n={len(rc_times)})")

# Remediation
rem_times = []
for b in bugs:
    t0 = time.perf_counter()
    RemediationAgent().analyze(RemediationRequest(
        bug_id=b["bug_id"], title=b["title"], description=b["description"],
        error_log=b["error_log"], stack_trace=b["stack_trace"]))
    rem_times.append(time.perf_counter() - t0)
print(f"Remediation: min={min(rem_times):.4f}s max={max(rem_times):.4f}s "
      f"mean={sum(rem_times)/len(rem_times):.4f}s (n={len(rem_times)})")

# Orchestration (end-to-end)
orch_times = []
for b in bugs:
    t0 = time.perf_counter()
    OrchestrationService().run_for_bug({
        "bug_id": b["bug_id"], "title": b["title"], "description": b["description"],
        "error_log": b["error_log"], "stack_trace": b["stack_trace"],
        "severity": b["severity"]}, force=True)
    orch_times.append(time.perf_counter() - t0)
print(f"Orchestration (E2E): min={min(orch_times):.4f}s max={max(orch_times):.4f}s "
      f"mean={sum(orch_times)/len(orch_times):.4f}s (n={len(orch_times)})")
print()

timing_data = {
    "warmup_seconds": round(warmup_time, 3),
    "n_bugs": len(bugs),
    "triage": {"min": round(min(triage_times),4), "max": round(max(triage_times),4),
               "mean": round(sum(triage_times)/len(triage_times),4)},
    "log_analysis": {"min": round(min(log_times),4), "max": round(max(log_times),4),
                     "mean": round(sum(log_times)/len(log_times),4)},
    "duplicate_detection": {"min": round(min(dup_times),4), "max": round(max(dup_times),4),
                            "mean": round(sum(dup_times)/len(dup_times),4)},
    "root_cause": {"min": round(min(rc_times),4), "max": round(max(rc_times),4),
                   "mean": round(sum(rc_times)/len(rc_times),4)},
    "remediation": {"min": round(min(rem_times),4), "max": round(max(rem_times),4),
                    "mean": round(sum(rem_times)/len(rem_times),4)},
    "orchestration_e2e": {"min": round(min(orch_times),4), "max": round(max(orch_times),4),
                          "mean": round(sum(orch_times)/len(orch_times),4)},
}
with open(ROOT / "tests" / "eval" / "timing_results.json", "w") as f:
    json.dump(timing_data, f, indent=2)

print("All results saved to tests/eval/*.json")
print("DONE")
