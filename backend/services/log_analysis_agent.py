"""Log Analysis Agent service (Milestone 2.2).

Parses error messages, application logs, and stack traces to identify:
- Exception type(s) (Python and Java formats)
- Error message and supporting messages
- Failure point (file, class, method, line number)
- Probable code path (ordered stack frames)

All extraction is regex-based and deterministic. No files are executed.
No values are invented — missing fields remain null.

Original bug data is never modified; log analysis results are stored
separately in MongoDB (or in-memory fallback).
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "backend" / ".env")

import re
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from backend.services.schemas import (
    CodePathFrame,
    DetectedException,
    LogAnalysisConfidence,
    LogAnalysisRequest,
    LogAnalysisResponse,
)

# ---------------------------------------------------------------------------
# Safety limits
# ---------------------------------------------------------------------------

MAX_LOG_CHARS = 50_000
HEAD_CHARS = 20_000
TAIL_CHARS = 20_000

# ---------------------------------------------------------------------------
# Exception type canonicalization map
# ---------------------------------------------------------------------------

EXCEPTION_CANONICAL_MAP: Dict[str, str] = {
    "nullpointerexception": "NullPointerException",
    "nullreferenceexception": "NullReferenceException",
    "null pointer": "NullPointerException",
    "nullreference": "NullReferenceException",
    "typeerror": "TypeError",
    "valueerror": "ValueError",
    "indexerror": "IndexError",
    "attributeerror": "AttributeError",
    "runtimeerror": "RuntimeError",
    "importerror": "ImportError",
    "modulenotfounderror": "ImportError",
    "connectionerror": "ConnectionError",
    "sqlexception": "DatabaseError",
    "sqlstate": "DatabaseError",
    "datasource": "DatabaseError",
    "jdbc": "DatabaseError",
    "databaseerror": "DatabaseError",
    "operationalerror": "DatabaseError",
    "integrityerror": "DatabaseError",
    "programmingerror": "DatabaseError",
    "timeout": "TimeoutError",
    "timed out": "TimeoutError",
    "socketetimeout": "TimeoutError",
    "connecttimeout": "TimeoutError",
}

CANONICAL_EXCEPTION_TYPES: List[str] = [
    "NullPointerException",
    "NullReferenceException",
    "TypeError",
    "ValueError",
    "IndexError",
    "AttributeError",
    "RuntimeError",
    "ImportError",
    "ConnectionError",
    "DatabaseError",
    "TimeoutError",
]


def _clamp(value: float, lo: float = 0.05, hi: float = 0.95) -> float:
    """Clamp a confidence value to [lo, hi]."""
    return max(lo, min(hi, value))


def _safe_truncate(
    text: str,
    max_chars: int = MAX_LOG_CHARS,
    head_chars: int = HEAD_CHARS,
    tail_chars: int = TAIL_CHARS,
) -> Tuple[str, bool]:
    """Truncate a very long log while preserving head and tail sections."""
    if len(text) <= max_chars:
        return text, False
    head = text[:head_chars]
    tail = text[-tail_chars:]
    truncated = (
        head
        + f"\n\n[... LOG TRUNCATED: {len(text) - head_chars - tail_chars} characters omitted ...]\n\n"
        + tail
    )
    return truncated, True


def _normalize_exception_type(raw: str) -> Optional[str]:
    """Map a raw exception name to a canonical type, or None if unrecognized."""
    key = raw.strip().lower()
    for canon in CANONICAL_EXCEPTION_TYPES:
        if canon.lower() == key:
            return canon
    for pattern, canon in EXCEPTION_CANONICAL_MAP.items():
        if pattern in key:
            return canon
    return None


def _is_application_frame(
    file_path: Optional[str],
    class_name: Optional[str],
    method: Optional[str],
) -> bool:
    """Heuristic: determine if a stack frame belongs to application code."""
    if not file_path and not class_name:
        return False
    combined = " ".join(filter(None, [file_path or "", class_name or ""])).lower()
    library_indicators = [
        "java.lang.", "java.util.", "java.io.", "java.net.", "java.sql.",
        "javax.", "org.springframework", "org.hibernate", "org.apache.",
        "com.sun.", "sun.reflect", "jdk.internal",
        "site-packages", "/lib/", "lib/python", "importlib", "traceback",
        "logging.", "threading.", "multiprocessing.",
    ]
    for indicator in library_indicators:
        if indicator in combined:
            return False
    if file_path and not any(
        x in combined for x in ["<", ">", "<frozen>", "importlib"]
    ):
        return True
    return False


# ---------------------------------------------------------------------------
# Python traceback parsing
# ---------------------------------------------------------------------------

_PYTHON_TRACEBACK_HEADER = re.compile(
    r"Traceback \(most recent call last\):"
)

_PYTHON_FRAME = re.compile(
    r'File "([^"]+)", line (\d+), in ([^\n]+)'
)

_PYTHON_EXCEPTION_LINE = re.compile(
    r"^([\w.]+?(?:Error|Exception)):\s*(.*)$", re.MULTILINE
)

_PYTHON_ANY_EXCEPTION = re.compile(
    r"\b(\w+(?:Error|Exception))\b"
)


def _parse_python_traceback(text: str) -> Dict[str, Any]:
    """Parse a Python traceback.

    Returns a dict with format_detected, exception_type, detected_exceptions,
    error_message, supporting_messages, failure fields, code_path, and counts.
    """
    result: Dict[str, Any] = {
        "format_detected": "python_traceback",
        "exception_type": None,
        "detected_exceptions": [],
        "error_message": None,
        "supporting_messages": [],
        "failure_file": None,
        "failure_class": None,
        "failure_method": None,
        "failure_line": None,
        "code_path": [],
        "library_frames_count": 0,
        "app_frames_count": 0,
        "raw_frames": [],
    }

    exception_matches = list(_PYTHON_EXCEPTION_LINE.finditer(text))
    detected: List[DetectedException] = []
    seen_types: OrderedDict = OrderedDict()

    for idx, match in enumerate(exception_matches):
        raw_type = match.group(1)
        canon = _normalize_exception_type(raw_type)
        if canon and canon not in seen_types:
            seen_types[canon] = True
            detected.append(DetectedException(
                exception_type=canon,
                raw_match=match.group(0),
                is_primary=False,
                is_chained=idx > 0,
                position=idx,
            ))

    if detected:
        for i, exc in enumerate(detected):
            exc.is_primary = (i == len(detected) - 1)
        result["detected_exceptions"] = detected
        result["exception_type"] = detected[-1].exception_type
    else:
        for match in _PYTHON_ANY_EXCEPTION.finditer(text):
            raw_type = match.group(1)
            canon = _normalize_exception_type(raw_type)
            if canon and canon not in seen_types:
                seen_types[canon] = True
                detected.append(DetectedException(
                    exception_type=canon,
                    raw_match=match.group(0),
                    is_primary=True,
                    is_chained=False,
                    position=len(detected),
                ))
        if detected:
            result["detected_exceptions"] = detected
            result["exception_type"] = detected[0].exception_type

    if exception_matches:
        last_match = exception_matches[-1]
        result["error_message"] = last_match.group(2).strip() if last_match.group(2) else None

    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("File ") and not line.startswith("Traceback"):
            if not _PYTHON_EXCEPTION_LINE.match(line):
                if line not in result["supporting_messages"]:
                    result["supporting_messages"].append(line)
    result["supporting_messages"] = result["supporting_messages"][:10]

    frame_matches = list(_PYTHON_FRAME.finditer(text))
    frames: List[CodePathFrame] = []
    lib_count = 0
    app_count = 0

    for match in frame_matches:
        file_path = match.group(1)
        line_num = int(match.group(2)) if match.group(2).isdigit() else None
        method = match.group(3)
        class_name = None

        is_app = _is_application_frame(file_path, class_name, method)
        if is_app:
            app_count += 1
        else:
            lib_count += 1

        frames.append(CodePathFrame(
            file=file_path,
            class_name=class_name,
            method=method,
            line=line_num,
            is_application_frame=is_app,
        ))
        result["raw_frames"].append({
            "file": file_path,
            "line": line_num,
            "method": method,
            "is_application_frame": is_app,
        })

    frames.reverse()
    result["code_path"] = frames[:10]
    result["library_frames_count"] = lib_count
    result["app_frames_count"] = app_count

    if frames:
        innermost = frames[0]
        result["failure_file"] = innermost.file
        result["failure_method"] = innermost.method
        result["failure_line"] = innermost.line
        if innermost.file:
            import os as _os
            base = _os.path.basename(innermost.file)
            if base.endswith(".py"):
                result["failure_class"] = base[:-3]
            else:
                result["failure_class"] = base

    return result



# ---------------------------------------------------------------------------
# Java stack trace parsing
# ---------------------------------------------------------------------------

_JAVA_HEADER = re.compile(
    r'^(?:Exception in thread ".*?" )?([\w.$]+(?:Error|Exception)):?\s*(.*)$',
    re.MULTILINE,
)

_JAVA_FRAME = re.compile(
    r"\tat\s+([\w.$]+)\.([\w$]+)\(([^:]+):(\d+)\)"
)

_JAVA_CAUSED_BY = re.compile(
    r"Caused by:\s+([\w.$]+(?:Error|Exception)):?\s*(.*)$", re.MULTILINE
)


def _parse_java_stack_trace(text: str) -> Dict[str, Any]:
    """Parse a Java stack trace.

    Returns the same dict shape as _parse_python_traceback.
    """
    result: Dict[str, Any] = {
        "format_detected": "java_stack_trace",
        "exception_type": None,
        "detected_exceptions": [],
        "error_message": None,
        "supporting_messages": [],
        "failure_file": None,
        "failure_class": None,
        "failure_method": None,
        "failure_line": None,
        "code_path": [],
        "library_frames_count": 0,
        "app_frames_count": 0,
        "raw_frames": [],
    }

    detected: List[DetectedException] = []
    seen_types: OrderedDict = OrderedDict()

    main_match = _JAVA_HEADER.search(text)
    if main_match:
        raw_type = main_match.group(1)
        canon = _normalize_exception_type(raw_type)
        if canon:
            if canon not in seen_types:
                seen_types[canon] = True
                detected.append(DetectedException(
                    exception_type=canon,
                    raw_match=main_match.group(0),
                    is_primary=False,
                    is_chained=False,
                    position=0,
                ))
                result["error_message"] = main_match.group(2).strip() if main_match.group(2) else None

    caused_matches = list(_JAVA_CAUSED_BY.finditer(text))
    for idx, match in enumerate(caused_matches):
        raw_type = match.group(1)
        canon = _normalize_exception_type(raw_type)
        if canon and canon not in seen_types:
            seen_types[canon] = True
            detected.append(DetectedException(
                exception_type=canon,
                raw_match=match.group(0),
                is_primary=False,
                is_chained=True,
                position=idx + 1,
            ))

    if detected:
        for i, exc in enumerate(detected):
            exc.is_primary = (i == len(detected) - 1)
        result["detected_exceptions"] = detected
        result["exception_type"] = detected[-1].exception_type
        if caused_matches:
            result["error_message"] = caused_matches[-1].group(2).strip() if caused_matches[-1].group(2) else None
        elif main_match:
            result["error_message"] = main_match.group(2).strip() if main_match.group(2) else None
    else:
        result["exception_type"] = None
        result["error_message"] = None

    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("\tat "):
            if not _JAVA_HEADER.match(line) and not _JAVA_CAUSED_BY.match(line):
                if line not in result["supporting_messages"]:
                    result["supporting_messages"].append(line)
    result["supporting_messages"] = result["supporting_messages"][:10]

    frame_matches = list(_JAVA_FRAME.finditer(text))
    frames: List[CodePathFrame] = []
    lib_count = 0
    app_count = 0

    for match in frame_matches:
        full_class = match.group(1)
        method = match.group(2)
        file_path = match.group(3)
        line_num = int(match.group(4)) if match.group(4).isdigit() else None

        class_name = full_class.split(".")[-1] if full_class else None

        is_app = _is_application_frame(file_path, class_name, method)
        if is_app:
            app_count += 1
        else:
            lib_count += 1

        frames.append(CodePathFrame(
            file=file_path,
            class_name=class_name,
            method=method,
            line=line_num,
            is_application_frame=is_app,
        ))
        result["raw_frames"].append({
            "file": file_path,
            "class": class_name,
            "method": method,
            "line": line_num,
            "is_application_frame": is_app,
        })

    result["code_path"] = frames[:10]
    result["library_frames_count"] = lib_count
    result["app_frames_count"] = app_count

    if frames:
        first = frames[0]
        result["failure_file"] = first.file
        result["failure_class"] = first.class_name
        result["failure_method"] = first.method
        result["failure_line"] = first.line

    return result



# ---------------------------------------------------------------------------
# Application log parsing
# ---------------------------------------------------------------------------

_LOG_LEVEL_LINE = re.compile(
    r"^(?:\[?[\d\-:T\sZ]+\]?\s*)?(ERROR|FATAL|SEVERE|CRITICAL)[:\s]+(.*)$",
    re.IGNORECASE | re.MULTILINE,
)

_APP_EXCEPTION_IN_LOG = re.compile(
    r"\b(\w+(?:Error|Exception))\b(?:[:\s]+(.*))?",
    re.IGNORECASE,
)


def _parse_application_log(text: str) -> Dict[str, Any]:
    """Parse a generic application log with ERROR/FATAL/SEVERE lines.

    Returns the same dict shape as other parsers.
    """
    result: Dict[str, Any] = {
        "format_detected": "application_log",
        "exception_type": None,
        "detected_exceptions": [],
        "error_message": None,
        "supporting_messages": [],
        "failure_file": None,
        "failure_class": None,
        "failure_method": None,
        "failure_line": None,
        "code_path": [],
        "library_frames_count": 0,
        "app_frames_count": 0,
        "raw_frames": [],
    }

    level_matches = list(_LOG_LEVEL_LINE.finditer(text))
    detected: List[DetectedException] = []
    seen_types: OrderedDict = OrderedDict()

    primary_set = False
    for idx, match in enumerate(level_matches):
        level = match.group(1).upper()
        message = match.group(2).strip() if match.group(2) else ""

        exc_match = _APP_EXCEPTION_IN_LOG.search(message)
        canon = None
        if exc_match:
            raw_type = exc_match.group(1)
            canon = _normalize_exception_type(raw_type)

        if canon and canon not in seen_types:
            seen_types[canon] = True
            detected.append(DetectedException(
                exception_type=canon,
                raw_match=match.group(0),
                is_primary=not primary_set,
                is_chained=primary_set,
                position=idx,
            ))
            primary_set = True

        if not result["error_message"]:
            result["error_message"] = message or f"{level} logged"
            result["supporting_messages"].append(match.group(0))

    if not detected:
        for match in _APP_EXCEPTION_IN_LOG.finditer(text):
            raw_type = match.group(1)
            canon = _normalize_exception_type(raw_type)
            if canon and canon not in seen_types:
                seen_types[canon] = True
                detected.append(DetectedException(
                    exception_type=canon,
                    raw_match=match.group(0),
                    is_primary=True,
                    is_chained=False,
                    position=len(detected),
                ))
        if detected:
            result["detected_exceptions"] = detected
            result["exception_type"] = detected[0].exception_type
    else:
        result["detected_exceptions"] = detected
        result["exception_type"] = detected[0].exception_type if detected else None

    result["library_frames_count"] = 0
    result["app_frames_count"] = 0

    return result


# ---------------------------------------------------------------------------
# Log format detection
# ---------------------------------------------------------------------------

def _detect_log_format(text: str) -> str:
    """Detect the log format from text content."""
    if _PYTHON_TRACEBACK_HEADER.search(text):
        return "python_traceback"
    if _JAVA_HEADER.search(text) or "Exception in thread" in text:
        return "java_stack_trace"
    if _LOG_LEVEL_LINE.search(text):
        return "application_log"
    return "unknown"


# ---------------------------------------------------------------------------
# Unknown / unstructured log parsing
# ---------------------------------------------------------------------------

def _parse_unknown(text: str) -> Dict[str, Any]:
    """Best-effort extraction for logs that match no known format.

    Never invents a stack trace. Only pulls out exception-like tokens and
    non-empty message lines that are actually present in the text.
    """
    result: Dict[str, Any] = {
        "format_detected": "unknown",
        "exception_type": None,
        "detected_exceptions": [],
        "error_message": None,
        "supporting_messages": [],
        "failure_file": None,
        "failure_class": None,
        "failure_method": None,
        "failure_line": None,
        "code_path": [],
        "library_frames_count": 0,
        "app_frames_count": 0,
        "raw_frames": [],
    }

    seen_types: OrderedDict = OrderedDict()
    detected: List[DetectedException] = []
    for match in _APP_EXCEPTION_IN_LOG.finditer(text):
        raw_type = match.group(1)
        canon = _normalize_exception_type(raw_type)
        if canon and canon not in seen_types:
            seen_types[canon] = True
            detected.append(DetectedException(
                exception_type=canon,
                raw_match=match.group(0).strip(),
                is_primary=len(detected) == 0,
                is_chained=len(detected) > 0,
                position=len(detected),
            ))
    if detected:
        result["detected_exceptions"] = detected
        result["exception_type"] = detected[0].exception_type

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line not in result["supporting_messages"]:
            result["supporting_messages"].append(line)
    result["supporting_messages"] = result["supporting_messages"][:10]

    if result["supporting_messages"]:
        preferred = None
        for line in result["supporting_messages"]:
            if any(k in line.lower() for k in ("error", "fail", "exception", "fatal")):
                preferred = line
                break
        result["error_message"] = preferred or result["supporting_messages"][0]

    return result


# ---------------------------------------------------------------------------
# Confidence calculation (heuristic extraction-completeness score)
# ---------------------------------------------------------------------------

# Weights sum to 1.0. Each dimension is scored in [0, 1].
_CONFIDENCE_WEIGHTS: Dict[str, float] = {
    "format_detection": 0.15,
    "exception_detection": 0.30,
    "error_message": 0.20,
    "failure_point": 0.20,
    "code_path": 0.15,
}

_CONFIDENCE_FIELDS: List[str] = [
    "exception_type",
    "error_message",
    "failure_file",
    "failure_class",
    "failure_method",
    "failure_line",
    "code_path",
    "log_format",
]


def _compute_confidence(parsed: Dict[str, Any]) -> LogAnalysisConfidence:
    """Compute a heuristic extraction-completeness confidence breakdown.

    Formula: weighted mean of five sub-scores, clamped to [0.0, 0.95].
      format_detection   - 1.0 when a known format was identified
      exception_detection- 1.0 when at least one exception was extracted
      error_message      - 1.0 when an error message was extracted
      failure_point      - fraction of {file, class, method, line} present
      code_path          - 0.6 base + 0.1 per application frame (max 1.0)
    """
    format_score = 1.0 if parsed["format_detected"] != "unknown" else 0.0
    exception_score = 1.0 if parsed["detected_exceptions"] else 0.0
    message_score = 1.0 if parsed["error_message"] else 0.0

    failure_parts = [
        parsed["failure_file"],
        parsed["failure_class"],
        parsed["failure_method"],
        parsed["failure_line"],
    ]
    failure_score = sum(1 for p in failure_parts if p) / len(failure_parts)

    if parsed["code_path"]:
        app_frames = sum(1 for f in parsed["code_path"] if f.is_application_frame)
        code_path_score = min(1.0, 0.6 + 0.1 * app_frames)
    else:
        code_path_score = 0.0

    scores = {
        "format_detection": format_score,
        "exception_detection": exception_score,
        "error_message": message_score,
        "failure_point": failure_score,
        "code_path": code_path_score,
    }
    overall = sum(_CONFIDENCE_WEIGHTS[k] * scores[k] for k in _CONFIDENCE_WEIGHTS)
    overall = max(0.0, min(0.95, overall))

    extracted_fields: List[str] = []
    missing_fields: List[str] = []
    field_presence = {
        "exception_type": bool(parsed["exception_type"]),
        "error_message": bool(parsed["error_message"]),
        "failure_file": bool(parsed["failure_file"]),
        "failure_class": bool(parsed["failure_class"]),
        "failure_method": bool(parsed["failure_method"]),
        "failure_line": parsed["failure_line"] is not None,
        "code_path": bool(parsed["code_path"]),
        "log_format": parsed["format_detected"] != "unknown",
    }
    for name in _CONFIDENCE_FIELDS:
        if field_presence.get(name):
            extracted_fields.append(name)
        else:
            missing_fields.append(name)

    return LogAnalysisConfidence(
        overall=round(overall, 4),
        exception_detection=round(exception_score, 4),
        error_message=round(message_score, 4),
        failure_point=round(failure_score, 4),
        code_path=round(code_path_score, 4),
        format_detection=round(format_score, 4),
        extracted_fields=extracted_fields,
        missing_fields=missing_fields,
    )


# ---------------------------------------------------------------------------
# Reasoning builder
# ---------------------------------------------------------------------------

def _build_reasoning(
    parsed: Dict[str, Any],
    format_detected: str,
    truncated: bool,
) -> str:
    """Compose human-readable reasoning using [EXTRACTED]/[INFERRED]/[DEFAULT]."""
    parts: List[str] = []

    if format_detected == "unknown":
        parts.append(
            "[DEFAULT] Log format could not be identified; parsed as unstructured text."
        )
    else:
        parts.append(f"[EXTRACTED] Detected log format: {format_detected}.")

    if parsed["exception_type"]:
        parts.append(
            f"[EXTRACTED] Primary exception type: {parsed['exception_type']}."
        )
        if len(parsed["detected_exceptions"]) > 1:
            types = ", ".join(e.exception_type for e in parsed["detected_exceptions"])
            parts.append(
                f"[INFERRED] Multiple exceptions detected ({types}); the last "
                f"detected exception '{parsed['exception_type']}' is treated as primary "
                f"without assuming the first is the root cause."
            )
    else:
        parts.append("[DEFAULT] No recognized exception type could be extracted.")

    if parsed["error_message"]:
        parts.append(f"[EXTRACTED] Error message: \"{parsed['error_message']}\".")
    else:
        parts.append("[DEFAULT] No error message could be extracted.")

    if parsed["failure_file"] or parsed["failure_method"] or parsed["failure_line"]:
        fp_bits: List[str] = []
        if parsed["failure_file"]:
            fp_bits.append(f"file={parsed['failure_file']}")
        if parsed["failure_method"]:
            fp_bits.append(f"method={parsed['failure_method']}")
        if parsed["failure_line"] is not None:
            fp_bits.append(f"line={parsed['failure_line']}")
        parts.append("[EXTRACTED] Failure point: " + ", ".join(fp_bits) + ".")

        if parsed["failure_class"]:
            if format_detected == "python_traceback":
                parts.append(
                    f"[INFERRED] Failure class '{parsed['failure_class']}' derived "
                    f"from the source file name."
                )
            else:
                parts.append(
                    f"[EXTRACTED] Failure class: {parsed['failure_class']}."
                )
    else:
        parts.append("[DEFAULT] No failure point (file/class/method/line) was extracted.")

    if parsed["code_path"]:
        parts.append(
            f"[EXTRACTED] Probable code path contains {len(parsed['code_path'])} frame(s) "
            f"({parsed['app_frames_count']} application, "
            f"{parsed['library_frames_count']} library)."
        )
    else:
        parts.append("[DEFAULT] No stack frames were extracted; code path is empty.")

    if truncated:
        parts.append(
            "[INFERRED] Log exceeded 50,000 characters; the beginning and ending "
            "sections were preserved for analysis."
        )

    return " ".join(parts)


def _determine_status(parsed: Dict[str, Any]) -> str:
    """Classify analysis completeness from extracted signals."""
    has_text = bool(
        parsed["format_detected"] != "unknown"
        or parsed["error_message"]
        or parsed["supporting_messages"]
    )
    if not has_text:
        return "insufficient_data"

    has_exception = bool(parsed["exception_type"])
    has_failure_point = bool(
        parsed["failure_file"] or parsed["failure_method"] or parsed["failure_line"]
    )
    if has_exception and has_failure_point:
        return "completed"
    if has_exception or has_failure_point or parsed["error_message"]:
        return "partial"
    return "insufficient_data"


# ---------------------------------------------------------------------------
# Log Analysis Agent
# ---------------------------------------------------------------------------

class LogAnalysisAgent:
    """Parses logs/stack traces into structured, evidence-based findings."""

    def __init__(self) -> None:
        self._collection = None

    # -- internal: build parsed result from a request ---------------------

    @staticmethod
    def _compose_log_text(request: LogAnalysisRequest) -> str:
        """Combine request fields into a single log string (priority order)."""
        parts: List[str] = []
        for field in (
            request.stack_trace,
            request.error_log,
            request.raw_log,
            request.description,
        ):
            if field and field.strip():
                parts.append(field.strip())
        return "\n".join(parts)

    def _parse(self, text: str) -> Tuple[Dict[str, Any], bool]:
        """Truncate if needed, detect format, and dispatch to the right parser."""
        truncated_text, was_truncated = _safe_truncate(text)
        format_detected = _detect_log_format(truncated_text)

        if format_detected == "python_traceback":
            parsed = _parse_python_traceback(truncated_text)
        elif format_detected == "java_stack_trace":
            parsed = _parse_java_stack_trace(truncated_text)
        elif format_detected == "application_log":
            parsed = _parse_application_log(truncated_text)
        else:
            parsed = _parse_unknown(truncated_text)

        return parsed, was_truncated

    # -- public analysis entry point --------------------------------------

    def analyze(self, request: LogAnalysisRequest) -> LogAnalysisResponse:
        """Run the full log analysis pipeline on a request."""
        text = self._compose_log_text(request)

        if not text.strip():
            parsed, was_truncated = {
                "format_detected": "unknown",
                "exception_type": None,
                "detected_exceptions": [],
                "error_message": None,
                "supporting_messages": [],
                "failure_file": None,
                "failure_class": None,
                "failure_method": None,
                "failure_line": None,
                "code_path": [],
                "library_frames_count": 0,
                "app_frames_count": 0,
                "raw_frames": [],
            }, False
        else:
            parsed, was_truncated = self._parse(text)

        format_detected = parsed["format_detected"]
        confidence = _compute_confidence(parsed)
        reasoning = _build_reasoning(parsed, format_detected, was_truncated)
        status = _determine_status(parsed)

        bug_id = request.bug_id or str(uuid.uuid4())

        response = LogAnalysisResponse(
            bug_id=bug_id,
            exception_type=parsed["exception_type"],
            detected_exceptions=parsed["detected_exceptions"],
            error_message=parsed["error_message"],
            supporting_messages=parsed["supporting_messages"],
            failure_file=parsed["failure_file"],
            failure_class=parsed["failure_class"],
            failure_method=parsed["failure_method"],
            failure_line=parsed["failure_line"],
            probable_code_path=parsed["code_path"],
            log_format_detected=format_detected,
            confidence=confidence,
            analysis_reasoning=reasoning,
            analysis_status=status,
            storage_status="retained_in_memory",
        )

        response.storage_status = self.store_result(response)
        return response

    # -- storage -----------------------------------------------------------

    def store_result(self, result: LogAnalysisResponse) -> str:
        """Persist log analysis separately from original bug data.

        Uses MongoDB 'log_analysis_results' collection when available;
        otherwise falls back to an in-memory list.
        """
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["log_analysis_results"]
                doc = result.model_dump()
                doc["stored_at"] = datetime.now(timezone.utc).isoformat()
                coll.insert_one(doc)
                return "stored_in_mongodb"
        except Exception:
            pass

        try:
            if not hasattr(LogAnalysisAgent, "_local_results"):
                LogAnalysisAgent._local_results = []  # type: ignore[attr-defined]
            LogAnalysisAgent._local_results.append(result)  # type: ignore[attr-defined]
            print("WARNING: MongoDB unavailable. Log analysis result retained in memory (will not persist across restarts).")
            return "retained_in_memory"
        except Exception:
            return "storage_failed"

    @classmethod
    def get_stored_result(cls, bug_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a previously stored log analysis result by bug_id."""
        try:
            from pymongo import MongoClient
            import os

            mongo_url = os.getenv("MONGODB_URL")
            if mongo_url:
                client = MongoClient(mongo_url, serverSelectionTimeoutMS=3000)
                db = client["bug_diagnosis_db"]
                coll = db["log_analysis_results"]
                doc = coll.find_one({"bug_id": bug_id}, {"_id": 0})
                if doc is not None:
                    return doc
        except Exception:
            pass

        local = getattr(cls, "_local_results", [])
        for item in local:
            if getattr(item, "bug_id", None) == bug_id:
                return item.model_dump() if hasattr(item, "model_dump") else item
        return None
