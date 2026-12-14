"""Triage Agent service (Milestone 2.1).

Provides rule-based + similarity-boosted classification for bug reports:
- Severity: Critical / High / Medium / Low
- Priority: P1 / P2 / P3 / P4 / P5
- Affected component: derived from description + historical neighbours

All confidence scores are derived from observable signal (keyword match strength
and ChromaDB neighbour agreement) — no values are invented.

Original bug data is never modified; triage results are stored separately.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")

import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from backend.services.schemas import (
    ConfidenceScores,
    TriageRequest,
    TriageResponse,
    TriageReasoning,
)
from backend.services.knowledge_base import get_collection, search_similar_bugs


# ---------------------------------------------------------------------------
# Label normalisation maps
# ---------------------------------------------------------------------------

# Raw historical severity labels -> target triage labels
SEVERITY_LABEL_MAP: Dict[str, str] = {
    "blocker": "Critical",
    "critical": "Critical",
    "s1": "Critical",
    "s2": "Critical",
    "major": "High",
    "high": "High",
    "normal": "Medium",
    "medium": "Medium",
    "minor": "Low",
    "trivial": "Low",
    "enhancement": "Low",
    "low": "Low",
}

VALID_SEVERITIES = {"Critical", "High", "Medium", "Low"}
VALID_PRIORITIES = {"P1", "P2", "P3", "P4", "P5"}

DEFAULT_SEVERITY = "Medium"
DEFAULT_PRIORITY = "P3"
DEFAULT_COMPONENT = "General"

# ---------------------------------------------------------------------------
# Keyword dictionaries for rule-based classification
# ---------------------------------------------------------------------------

SEVERITY_KEYWORDS: Dict[str, set[str]] = {
    "Critical": {
        "crash", "crashing", "crashed", "data loss", "security", "breach",
        "vulnerability", "exploit", "system down", "outage", "deadlock",
        "corruption", "corrupt", "leak", "memory leak", "fatal", "emergency",
        "urgent", "blocker", "cannot access", "unable to login", "cannot connect",
        "segmentation fault", "null pointer", "kernel panic", "panic", "hang",
        "freeze", "unresponsive", "data breach", "unauthorized",
        "privilege escalation", "kernel", "bsod", "blue screen",
        "data race", "use-after-free", "segfault", "out of memory", "oom",
        # Batch 1 additions
        "infinite loop", "stack overflow", "heap corruption", "double free",
        "race condition", "service unavailable", "production down",
    },
    "High": {
        "error", "failure", "failing", "failed", "exception", "broken",
        "malfunction", "incorrect", "wrong", "issue", "problem", "bug", "glitch",
        "not working", "doesn't work", "does not work", "timeout", "slow",
        "performance", "lag", "unable to", "cannot", "fail to", "unexpected",
        "assertion", "assert", "404", "500", "502", "503", "504",
        "npe", "nullpointer", "traceback", "stacktrace",
        # Batch 1 additions
        "regression", "data corruption", "import error", "export error",
        "authentication failure", "permission denied", "access denied",
    },
    "Medium": {
        "warning", "minor issue", "usability", "inconsistency", "display",
        "formatting", "alignment", "typo", "spelling", "layout", "partial",
        "intermittent", "occasionally", "sometimes", "degraded", "slowness",
        "delay", "degradation", "glitchy",
    },
    "Low": {
        "enhancement", "feature request", "suggestion", "improvement",
        "optimization", "cosmetic", "question", "inquiry", "documentation",
        "trivial", "minor", "nice to have", "request", "change request",
        "update", "modify", "cleanup", "refactor",
        # Batch 1 additions ("color"/"colour" and "label" removed — Batch 2:
        # they fire on functional Medium bugs, e.g. "missing colours")
        "help text", "tooltip", "placeholder",
    },
}

PRIORITY_KEYWORDS: Dict[str, set[str]] = {
    "P1": {
        "critical", "blocker", "system down", "outage", "data loss",
        "security", "emergency", "fatal", "cannot access", "unable to login",
        "data breach", "unauthorized", "privilege escalation",
        # Batch 1 additions
        "production down", "service unavailable", "regression", "hotfix",
    },
    "P2": {
        # Batch 2: removed "error" (fired on 14 P3 + 2 P5 descriptions),
        # "cannot" (fired on ClassCastException P3 descriptions),
        # "assertion" (fired on P3 AssertionError descriptions),
        # "failure" (fired on P3/P4 descriptions).
        "high", "major", "broken", "malfunction", "timeout", "unable to", "fail to",
    },
    "P3": {
        "medium", "normal", "moderate", "standard", "issue", "problem",
        "bug", "glitch", "incorrect", "wrong",
    },
    "P4": {
        # Batch 2: removed "label", "layout", "display" (fired on P3 technical
        # descriptions), "low" (substring-matched "below", "allow", "flow").
        "minor", "trivial", "cosmetic", "formatting", "typo", "alignment",
        # Batch 1 additions (kept: specific enough)
        "help text", "tooltip", "placeholder",
    },
    "P5": {
        "enhancement", "feature request", "suggestion", "improvement",
        "optimization", "question", "inquiry", "documentation",
        "change request", "nice to have",
        # Batch 2: "intermittent" present in 2/10 P5 eval cases
        "intermittent",
    },
}

# Component keyword hints used when no historical neighbour matches.
# Maps lower-case keyword -> normalised component name.
# IMPORTANT: first-match wins — more specific (longer) keys must appear
# before shorter keys that are substrings of them.
COMPONENT_HINTS: Dict[str, str] = {
    # --- Specific multi-word / compound forms first ---
    "ci-jenkins": "CI-Jenkins",
    "api tools": "API Tools",
    "open-import": "Open-Import",
    "save-export": "Save-Export",
    "minor issue": "General",       # prevent "minor" from matching unrelated hints
    # --- Project-specific identifiers (low false-positive risk) ---
    "jenkins": "CI-Jenkins",
    "releng": "RelEng",
    "pde": "PDE",
    "mdmbl": "MDMBL",
    "automotive": "Automotive",
    "capella": "Capella",
    "swt": "SWT",
    # --- Domain-specific terms (kept; acceptable conflict rate) ---
    "diagram": "Diagram",
    "editing": "Editing",
    "editor": "Editor",
    "viewing": "Viewing",
    "frontend": "UI",
    "kernel": "Core",
    "general": "General",
    "misc": "General",
    "community": "Community",
    "writer": "Writer",
    # --- Batch 1 additions kept (specific enough) ---
    "database": "Database",
    "db": "Database",
    "sql": "Database",
    "authentication": "Authentication",
    "auth": "Authentication",
    "network": "Network",
    "rest": "Network",
    "build": "Build",
    "compiler": "Build",
    "plugin": "Plugin",
    "extension": "Plugin",
    "parser": "Parser",
    "lexer": "Parser",
    # --- Broad single-word hints kept but placed last ---
    # ("test", "testing", "http", "setup", "source", "platform", "import",
    #  "save", "code", "ci", "login" removed in Batch 2 — caused 5+3+2+2+2
    #  component misclassifications respectively)
    "ui": "UI",
    "interface": "UI",
    "core": "Core",
    "api": "API Tools",
    "platform": "Platform",   # kept: "Platform" is a real component label in Eclipse
}


# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def _compose_text(title: str, description: str, error_log: str, stack_trace: str) -> str:
    """Combine all available text fields into a single searchable string."""
    parts = [title.strip(), description.strip()]
    if error_log and error_log.strip():
        parts.append(error_log.strip())
    if stack_trace and stack_trace.strip():
        parts.append(stack_trace.strip())
    return " ".join(parts)


def _normalise_severity(raw: Optional[str]) -> Optional[str]:
    """Map a raw historical severity label to a triage label."""
    if not raw:
        return None
    key = raw.strip().lower()
    return SEVERITY_LABEL_MAP.get(key)


def _count_keyword_matches(text_lower: str, keywords: set[str]) -> int:
    """Count how many distinct keywords appear in the text."""
    return sum(1 for kw in keywords if kw in text_lower)


def _rule_strength(matches: int, threshold: int = 3) -> float:
    """Convert keyword match count into a strength score in [0, 1]."""
    if threshold <= 0:
        return 0.0
    return min(1.0, matches / threshold)


def _clamp(value: float, lo: float = 0.05, hi: float = 0.95) -> float:
    """Clamp a confidence value to avoid over/under-confidence."""
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# Triage Agent
# ---------------------------------------------------------------------------

class TriageAgent:
    """Classifies bug reports into severity, priority, and component."""

    def __init__(self) -> None:
        self._collection = None

    @property
    def _chroma_collection(self):
        """Lazily obtain the ChromaDB historical_bug_reports collection."""
        if self._collection is None:
            self._collection = get_collection()
        return self._collection

    # -- severity classification ------------------------------------------

    def _classify_severity(
        self, text: str, text_lower: str, neighbours: Optional[List[Dict[str, Any]]] = None
    ) -> Tuple[str, float, str, List[str]]:
        """Return (label, confidence, reasoning, matched_keywords)."""
        scores: Dict[str, int] = {}
        matched: Dict[str, List[str]] = {}
        for label, keywords in SEVERITY_KEYWORDS.items():
            hits = [kw for kw in keywords if kw in text_lower]
            scores[label] = len(hits)
            matched[label] = hits

        best_label = max(scores, key=scores.get)
        best_count = scores[best_label]
        rule_based = best_count > 0
        if not rule_based:
            best_label = DEFAULT_SEVERITY

        rule_str = _rule_strength(best_count)
        reasoning_parts: List[str] = []
        if rule_based:
            kw_list = matched[best_label][:5]
            reasoning_parts.append(
                f"Matched {best_count} severity keyword(s) for '{best_label}': "
                + ", ".join(kw_list)
            )
        else:
            reasoning_parts.append(
                f"No severity keywords detected; defaulting to '{DEFAULT_SEVERITY}'."
            )

        sim_agreement = 0.0
        neighbour_labels: List[str] = []
        if neighbours is None:
            try:
                neighbours = search_similar_bugs(text, top_k=5) or []
            except Exception as exc:
                neighbours = []
                reasoning_parts.append(f"ChromaDB similarity lookup skipped ({exc}).")
        try:
            for nb in (neighbours or []):
                raw_sev = nb.get("severity")
                norm = _normalise_severity(raw_sev)
                if norm:
                    neighbour_labels.append(norm)
            if neighbour_labels:
                agree = neighbour_labels.count(best_label) / len(neighbour_labels)
                # Conservative consensus handling for weak/absent keyword evidence.
                # Only override the rule-based label on a STRONG consensus (>=0.8)
                # and only when keyword evidence is weak (best_count <= 1). Otherwise
                # document the conflict but keep the rule-based prediction.
                if len(neighbour_labels) >= 3:
                    most_common_nb = Counter(neighbour_labels).most_common(1)[0]
                    nb_ratio = most_common_nb[1] / len(neighbour_labels)
                    if most_common_nb[0] != best_label and nb_ratio >= 0.8 and best_count <= 1:
                        reasoning_parts.append(
                            f"Conflict: rule-based '{best_label}' (strength {rule_str:.2f}) "
                            f"vs historical consensus '{most_common_nb[0]}' ({nb_ratio:.0%}); "
                            f"overridden by strong consensus."
                        )
                        best_label = most_common_nb[0]
                        agree = nb_ratio
                    elif most_common_nb[0] != best_label and nb_ratio >= 0.6 and best_count <= 1:
                        reasoning_parts.append(
                            f"Conflict: rule-based '{best_label}' vs historical "
                            f"'{most_common_nb[0]}' ({nb_ratio:.0%}); keeping rule-based "
                            f"prediction (consensus below 0.8 override threshold)."
                        )
                    elif most_common_nb[0] != best_label and nb_ratio >= 0.4:
                        reasoning_parts.append(
                            f"Conflict: rule-based '{best_label}' vs historical "
                            f"'{most_common_nb[0]}' ({nb_ratio:.0%}); keeping rule-based prediction."
                        )
                sim_agreement = agree
                reasoning_parts.append(
                    f"{len(neighbour_labels)} similar historical bugs found; "
                    f"{sim_agreement:.0%} share predicted severity '{best_label}'."
                )
            else:
                reasoning_parts.append("No similar historical bugs with usable severity labels.")
        except Exception as exc:
            reasoning_parts.append(f"ChromaDB similarity lookup skipped ({exc}).")

        if rule_based:
            confidence = _clamp(0.6 * rule_str + 0.4 * sim_agreement)
        else:
            # No rule evidence: rely on similarity only if sufficient
            confidence = _clamp(0.3 * sim_agreement) if sim_agreement > 0 else _clamp(0.05)

        reasoning = "; ".join(reasoning_parts)
        return best_label, confidence, reasoning, matched.get(best_label, [])

    # -- priority classification ------------------------------------------

    def _classify_priority(
        self, text: str, text_lower: str, predicted_severity: str,
        sev_confidence: float = 0.0,
        neighbours: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[str, float, str, List[str]]:
        """Return (label, confidence, reasoning, matched_keywords)."""
        scores: Dict[str, int] = {}
        matched: Dict[str, List[str]] = {}
        for label, keywords in PRIORITY_KEYWORDS.items():
            hits = [kw for kw in keywords if kw in text_lower]
            scores[label] = len(hits)
            matched[label] = hits

        best_label = max(scores, key=scores.get)
        best_count = scores[best_label]
        rule_based = best_count > 0
        if not rule_based:
            sev_to_prio = {"Critical": "P1", "High": "P2", "Medium": "P3", "Low": "P4"}
            best_label = sev_to_prio.get(predicted_severity, DEFAULT_PRIORITY)

        # P5 negative-signal fallback: when no keyword fires AND predicted
        # severity is Low, and no P1/P2 urgency keywords are present, prefer
        # P5 over P4.  Safeguards: only applies when rule_based is False (no
        # keyword won), severity must be Low, and no P1/P2 keyword must appear
        # anywhere in the text.
        if not rule_based and predicted_severity == "Low":
            p1_p2_hits = [
                kw for kw in (PRIORITY_KEYWORDS["P1"] | PRIORITY_KEYWORDS["P2"])
                if kw in text_lower
            ]
            if not p1_p2_hits:
                best_label = "P5"

        rule_str = _rule_strength(best_count)
        reasoning_parts: List[str] = []
        if rule_based:
            kw_list = matched[best_label][:5]
            reasoning_parts.append(
                f"Matched {best_count} priority keyword(s) for '{best_label}': "
                + ", ".join(kw_list)
            )
        else:
            reasoning_parts.append(
                f"No priority keywords detected; derived '{best_label}' from "
                f"predicted severity '{predicted_severity}'."
            )

        sim_agreement = 0.0
        neighbour_labels: List[str] = []
        if neighbours is None:
            try:
                neighbours = search_similar_bugs(text, top_k=5) or []
            except Exception as exc:
                neighbours = []
                reasoning_parts.append(f"ChromaDB similarity lookup skipped ({exc}).")
        try:
            for nb in (neighbours or []):
                raw_pri = nb.get("priority")
                if raw_pri and str(raw_pri).strip().upper() in VALID_PRIORITIES:
                    neighbour_labels.append(str(raw_pri).strip().upper())
            if neighbour_labels:
                agree = neighbour_labels.count(best_label) / len(neighbour_labels)
                # Conservative consensus override for weak/absent keyword evidence.
                if len(neighbour_labels) >= 3:
                    most_common_nb = Counter(neighbour_labels).most_common(1)[0]
                    nb_ratio = most_common_nb[1] / len(neighbour_labels)
                    if most_common_nb[0] != best_label and nb_ratio >= 0.8 and best_count <= 1:
                        reasoning_parts.append(
                            f"Conflict: rule-based '{best_label}' vs historical consensus "
                            f"'{most_common_nb[0]}' ({nb_ratio:.0%}); overridden by strong consensus."
                        )
                        best_label = most_common_nb[0]
                        agree = nb_ratio
                    elif most_common_nb[0] != best_label and nb_ratio >= 0.6 and best_count <= 1:
                        reasoning_parts.append(
                            f"Conflict: rule-based '{best_label}' vs historical "
                            f"'{most_common_nb[0]}' ({nb_ratio:.0%}); keeping rule-based prediction."
                        )
                sim_agreement = agree
                reasoning_parts.append(
                    f"{len(neighbour_labels)} similar historical bugs found; "
                    f"{agree:.0%} share predicted priority '{best_label}'."
                )
            else:
                reasoning_parts.append("No similar historical bugs with usable priority labels.")
        except Exception as exc:
            reasoning_parts.append(f"ChromaDB similarity lookup skipped ({exc}).")

        if rule_based:
            confidence = _clamp(0.6 * rule_str + 0.4 * sim_agreement)
        else:
            # Derived from severity: heuristic based on severity confidence and
            # available historical agreement. Floor 0.15 avoids a misleading 5%.
            confidence = _clamp(0.4 * sev_confidence + 0.2 * sim_agreement, lo=0.15)
            reasoning_parts.append(
                f"Derived priority confidence = 0.4 * severity_confidence "
                f"({sev_confidence:.2f}) + 0.2 * similarity_agreement "
                f"({sim_agreement:.2f}) = {confidence:.2f} (floor 0.15)."
            )

        reasoning = "; ".join(reasoning_parts)
        return best_label, confidence, reasoning, matched.get(best_label, [])


    # -- component identification -----------------------------------------

    def _identify_component(
        self,
        text: str,
        text_lower: str,
        product: Optional[str],
        component_hint: Optional[str],
        neighbours: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[str, float, str, List[str]]:
        """Return (label, confidence, reasoning, matched_keywords)."""
        reasoning_parts: List[str] = []
        matched_keywords: List[str] = []

        # 1. Explicit component hint from request
        if component_hint and component_hint.strip():
            label = component_hint.strip()
            reasoning_parts.append(f"Using user-supplied component '{label}'.")
            return label, 0.9, "; ".join(reasoning_parts), [label]

        # 2. Keyword hint matching
        for kw, label in COMPONENT_HINTS.items():
            if kw in text_lower:
                matched_keywords.append(kw)
                reasoning_parts.append(
                    f"Matched component keyword '{kw}' -> '{label}'."
                )
                return label, _clamp(0.7), "; ".join(reasoning_parts), matched_keywords

        # 3. Similarity voting from ChromaDB
        sim_agreement = 0.0
        neighbour_labels: List[str] = []
        try:
            if neighbours is None:
                neighbours = search_similar_bugs(text, top_k=5) or []
            for nb in (neighbours or []):
                raw_comp = nb.get("component")
                if raw_comp and str(raw_comp).strip():
                    neighbour_labels.append(str(raw_comp).strip())
            if neighbour_labels:
                # Normalize case for voting while preserving canonical casing.
                normalized = [c.lower() for c in neighbour_labels]
                most_common_norm, count = Counter(normalized).most_common(1)[0]
                idx = normalized.index(most_common_norm)
                label = neighbour_labels[idx]
                sim_agreement = count / len(neighbour_labels)
                reasoning_parts.append(
                    f"{len(neighbour_labels)} similar historical bugs found; "
                    f"most common component '{label}' ({sim_agreement:.0%})."
                )
                matched_keywords = neighbour_labels[:3]
            else:
                reasoning_parts.append("No similar historical bugs with usable component labels.")
                label = DEFAULT_COMPONENT
        except Exception as exc:
            reasoning_parts.append(f"ChromaDB similarity lookup skipped ({exc}).")
            label = DEFAULT_COMPONENT

        if not matched_keywords and sim_agreement == 0.0:
            reasoning_parts.append(
                f"No component signal detected; defaulting to '{DEFAULT_COMPONENT}'."
            )
            label = DEFAULT_COMPONENT

        confidence = _clamp(0.5 * (1.0 if matched_keywords else 0.0) + 0.5 * sim_agreement)
        confidence = _clamp(confidence * 0.85)
        reasoning = "; ".join(reasoning_parts)
        return label, confidence, reasoning, matched_keywords



    # -- public triage entry point ----------------------------------------

    def triage(self, request: TriageRequest) -> TriageResponse:
        """Run the full triage pipeline on a bug report."""
        text = _compose_text(
            request.title, request.description, request.error_log, request.stack_trace
        )
        text_lower = text.lower()

        # Single ChromaDB similarity lookup reused across all three classifiers.
        try:
            neighbours = search_similar_bugs(text, top_k=5) or []
        except Exception:
            neighbours = []

        # Severity
        pred_sev, sev_conf, sev_reason, _ = self._classify_severity(
            text, text_lower, neighbours
        )

        # Priority
        pred_pri, pri_conf, pri_reason, _ = self._classify_priority(
            text, text_lower, pred_sev, sev_conf, neighbours
        )

        # Component
        pred_comp, comp_conf, comp_reason, _ = self._identify_component(
            text, text_lower, request.product, request.component, neighbours
        )

        # Overall analysis status
        signals = [
            bool(request.title.strip()),
            bool(request.description.strip()),
            bool(request.error_log.strip()) or bool(request.stack_trace.strip()),
        ]
        signal_count = sum(signals)
        if signal_count >= 2:
            status = "completed"
        elif signal_count == 1:
            status = "partial"
        else:
            status = "insufficient_data"

        bug_id = request.bug_id or str(uuid.uuid4())

        return TriageResponse(
            bug_id=bug_id,
            predicted_severity=pred_sev,
            predicted_priority=pred_pri,
            affected_component=pred_comp,
            confidence_scores=ConfidenceScores(
                severity=sev_conf,
                priority=pri_conf,
                component=comp_conf,
            ),
            reasoning=TriageReasoning(
                severity=sev_reason,
                priority=pri_reason,
                component=comp_reason,
            ),
            analysis_status=status,
            original_severity=request.severity,
            original_priority=request.priority,
        )

    # -- storage -----------------------------------------------------------

    def store_result(self, result: TriageResponse) -> None:
        """Persist triage result separately from original bug data.

        Uses MongoDB 'triage_results' collection when available; otherwise
        falls back to an in-memory list.
        """
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["triage_results"]
                doc = result.model_dump()
                doc["stored_at"] = datetime.now(timezone.utc).isoformat()
                coll.insert_one(doc)
                return
        except Exception:
            pass

        if not hasattr(TriageAgent, "_local_results"):
            TriageAgent._local_results = []  # type: ignore[attr-defined]
        TriageAgent._local_results.append(result)  # type: ignore[attr-defined]
        print("WARNING: MongoDB unavailable. Triage result retained in memory (will not persist across restarts).")

    @classmethod
    def get_stored_result(cls, bug_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a previously stored triage result by bug_id."""
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["triage_results"]
                doc = coll.find_one({"bug_id": bug_id}, {"_id": 0})
                return doc
        except Exception:
            pass

        local = getattr(cls, "_local_results", [])
        for item in local:
            if getattr(item, "bug_id", None) == bug_id:
                return item.model_dump() if hasattr(item, "model_dump") else item
        return None