"""Defect Pattern Analytics service (Milestone 4.1)."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

CSV_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "bugs_final.csv"

_cache = None

def _load_rows():
    global _cache
    if _cache is not None:
        return _cache
    rows = []
    try:
        with open(CSV_PATH, newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for r in reader:
                rows.append({k: (v.strip() if isinstance(v, str) else v) for k, v in r.items()})
    except Exception:
        rows = []
    _cache = rows
    return rows

def _submitted_bugs():
    try:
        from backend.main import app as _app
    except Exception:
        pass
    try:
        import backend.main as main_mod
        if main_mod.collection is not None:
            try:
                docs = list(main_mod.collection.find({}, {"_id": 0}))
                return docs, "mongodb"
            except Exception:
                pass
        return list(main_mod.local_bug_reports), "in_memory"
    except Exception:
        return [], "in_memory"

def get_overview() -> Dict:
    rows = _load_rows()
    submitted, source = _submitted_bugs()
    sev = Counter((r.get("severity") or "Unknown") for r in rows)
    pri = Counter((r.get("priority") or "Unknown") for r in rows)
    res = Counter((r.get("resolution") or "Unknown") for r in rows)
    # Add submitted bugs to combined without double counting historical ids
    hist_ids = {r.get("bug_id") for r in rows}
    extra = [b for b in submitted if b.get("bug_id") not in hist_ids]
    combined = len(rows) + len(extra)
    return {
        "historical_total": len(rows),
        "submitted_total": len(extra),
        "combined_total": combined,
        "severity_counts": dict(sev),
        "priority_counts": dict(pri),
        "resolution_counts": dict(res),
        "data_source": "historical_csv" if source != "mongodb" else "historical_csv+mongodb_submitted",
    }

def get_distributions(component=None, severity=None, priority=None) -> Dict:
    rows = _load_rows()
    if component:
        rows = [r for r in rows if r.get("component") == component]
    if severity:
        rows = [r for r in rows if r.get("severity") == severity]
    if priority:
        rows = [r for r in rows if r.get("priority") == priority]
    comp = Counter((r.get("component") or "Unknown") for r in rows)
    sev = Counter((r.get("severity") or "Unknown") for r in rows)
    pri = Counter((r.get("priority") or "Unknown") for r in rows)
    res = Counter((r.get("resolution") or "Unknown") for r in rows)
    # themes from short_description keywords (top words >3 chars, simple)
    words = Counter()
    stop = {"the","and","for","with","when","from","that","this","will","have","are","not","but","all","any","can","has","one","our","out","was","were"}
    for r in rows:
        txt=(r.get("short_description") or "").lower()
        for w in txt.replace('-',' ').replace('.',' ').replace(',',' ').split():
            if len(w)>3 and w.isalpha() and w not in stop:
                words[w]+=1
    themes=[w for w,_ in words.most_common(10)]
    return {
        "severity_counts": dict(sev),
        "priority_counts": dict(pri),
        "component_counts": dict(comp.most_common(20)),
        "resolution_counts": dict(res),
        "exception_counts": {},
        "top_themes": themes,
    }

def get_trends(start_date=None, end_date=None) -> Dict:
    rows=_load_rows()
    monthly=Counter(); weekly=Counter()
    for r in rows:
        d=r.get("created_date") or ""
        try:
            dt=datetime.strptime(d[:10], "%Y-%m-%d")
        except Exception:
            continue
        if start_date and dt.date().isoformat() < start_date:
            continue
        if end_date and dt.date().isoformat() > end_date:
            continue
        monthly[dt.strftime("%Y-%m")]+=1
        iso=dt.isocalendar()
        weekly[f"{iso.year}-W{iso.week:02d}"]+=1
    return {"monthly_counts": dict(sorted(monthly.items())), "weekly_counts": dict(sorted(weekly.items()))}

def get_exception_counts() -> Dict:
    # From BugContexts in memory / Mongo bug_contexts
    counts=Counter()
    try:
        from backend.services.orchestration_service import OrchestrationService
        svc=OrchestrationService()
        for ctx in svc._bug_contexts.values():
            if ctx.log_analysis and ctx.log_analysis.exception_type:
                counts[ctx.log_analysis.exception_type]+=1
    except Exception:
        pass
    return dict(counts)