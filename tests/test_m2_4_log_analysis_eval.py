"""Milestone 2.4 Stage A - Baseline evaluation for the Log Analysis Agent.

Curated synthetic logs with manually verified expected outputs. No agent changes.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from backend.services.schemas import LogAnalysisRequest
from backend.services.log_analysis_agent import LogAnalysisAgent

pytestmark = pytest.mark.safe

# ---------------------------------------------------------------------------
# Curated cases: (name, log_text, expected dict)
# expected uses None for fields that should not be present.
# ---------------------------------------------------------------------------
CASES = []

def add(name, log, expected):
    CASES.append({"name": name, "log": log, "expected": expected})


# 1. Python simple traceback
add("py_simple",
"""Traceback (most recent call last):
  File "app/main.py", line 42, in handler
    process(data)
  File "app/core.py", line 88, in process
    raise ValueError("bad input")
ValueError: bad input
""",
{"format": "python_traceback", "exception": "ValueError", "message": "bad input",
 "file": "app/core.py", "cls": "core", "method": "process", "line": 88,
 "code_path": [("app/core.py", "process", 88), ("app/main.py", "handler", 42)]})

# 2. Python single frame
add("py_single",
"""Traceback (most recent call last):
  File "x.py", line 10, in foo
    bar()
ValueError: oops
""",
{"format": "python_traceback", "exception": "ValueError", "message": "oops",
 "file": "x.py", "cls": "x", "method": "foo", "line": 10,
 "code_path": [("x.py", "foo", 10)]})

# 3. Java stack trace
add("java_simple",
"""Exception in thread "main" java.lang.NullPointerException: boom
\tat com.app.Service.run(Service.java:55)
\tat com.app.Main.main(Main.java:12)
""",
{"format": "java_stack_trace", "exception": "NullPointerException", "message": "boom",
 "file": "Service.java", "cls": "Service", "method": "run", "line": 55,
 "code_path": [("Service.java", "run", 55), ("Main.java", "main", 12)]})

# 4. Java chained
add("java_chained",
"""java.lang.NullPointerException: outer
\tat com.app.A.foo(A.java:10)
Caused by: java.lang.IndexError: inner
\tat com.app.A.foo(A.java:10)
""",
{"format": "java_stack_trace", "exception": "IndexError", "message": "inner",
 "file": "A.java", "cls": "A", "method": "foo", "line": 10,
 "code_path": [("A.java", "foo", 10), ("A.java", "foo", 10)],
 "detected": ["NullPointerException", "IndexError"]})

# 5. Application log
add("app_log",
"""2026-11-21 10:30:00 ERROR
Database connection failed.
Connection timeout exceeded.
""",
{"format": "application_log", "exception": None, "message": "Database connection failed.",
 "file": None, "cls": None, "method": None, "line": None, "code_path": []})

# 6. Empty log
add("empty",
"",
{"format": "unknown", "exception": None, "message": None,
 "file": None, "cls": None, "method": None, "line": None, "code_path": [],
 "status": "insufficient_data"})

# 7. Unstructured log
add("unstructured",
"""Application Error
Error: Unable to connect to database.
HTTP Status: 500
""",
{"format": "application_log", "exception": None, "message": "Unable to connect to database.",
 "file": None, "cls": None, "method": None, "line": None, "code_path": []})

# 8. Long log (>50k) with traceback at tail
add("long_log",
("y" * 60000) + "\nTraceback (most recent call last):\n  File \"a.py\", line 3, in f\n    g()\nValueError: boom\n",
{"format": "python_traceback", "exception": "ValueError", "message": "boom",
 "file": "a.py", "cls": "a", "method": "f", "line": 3,
 "code_path": [("a.py", "f", 3)]})

# 9. Incomplete trace (frame only, no exception)
add("incomplete",
"""File "x.py", line 10, in foo
    bar()
""",
{"format": "unknown", "exception": None, "message": None,
 "file": None, "cls": None, "method": None, "line": None, "code_path": []})

# 10. Chained python (two ValueErrors impossible distinct; use TypeError then ValueError via separate)
add("py_two_exceptions",
"""Traceback (most recent call last):
  File "a.py", line 1, in f
    g()
ValueError: first
Traceback (most recent call last):
  File "b.py", line 2, in g
    h()
TypeError: second
""",
{"format": "python_traceback", "exception": "TypeError", "message": "second",
 "file": "b.py", "cls": "b", "method": "g", "line": 2,
 "code_path": [("b.py", "g", 2), ("a.py", "f", 1)],
 "detected": ["ValueError", "TypeError"]})


@pytest.fixture(scope="module")
def agent():
    return LogAnalysisAgent()


def _run(agent, case):
    req = LogAnalysisRequest(bug_id=case["name"], raw_log=case["log"])
    # put log in error_log? Use raw_log to preserve long text; also error_log for short
    if len(case["log"]) <= 5000:
        req = LogAnalysisRequest(bug_id=case["name"], error_log=case["log"])
    return agent.analyze(req)


def test_log_analysis_baseline(agent, capsys):
    totals = {
        "format": 0, "format_ok": 0,
        "exception": 0, "exception_ok": 0,
        "message": 0, "message_ok": 0,
        "file": 0, "file_ok": 0,
        "cls": 0, "cls_ok": 0,
        "method": 0, "method_ok": 0,
        "line": 0, "line_ok": 0,
        "codepath_exact": 0, "codepath_exact_ok": 0,
        "codepath_partial": 0, "codepath_partial_ok": 0,
    }
    rows = []
    for case in CASES:
        exp = case["expected"]
        resp = _run(agent, case)
        # format
        totals["format"] += 1
        if resp.log_format_detected == exp["format"]:
            totals["format_ok"] += 1
        # exception
        totals["exception"] += 1
        if resp.exception_type == exp["exception"]:
            totals["exception_ok"] += 1
        # message (only where expected is not None)
        if exp.get("message") is not None or exp.get("message") is None:
            totals["message"] += 1
            if resp.error_message == exp["message"]:
                totals["message_ok"] += 1
        # file
        totals["file"] += 1
        if resp.failure_file == exp["file"]:
            totals["file_ok"] += 1
        # cls
        totals["cls"] += 1
        if resp.failure_class == exp["cls"]:
            totals["cls_ok"] += 1
        # method
        totals["method"] += 1
        if resp.failure_method == exp["method"]:
            totals["method_ok"] += 1
        # line
        totals["line"] += 1
        if resp.failure_line == exp["line"]:
            totals["line_ok"] += 1
        # code path exact sequence
        actual_cp = [(f.file, f.method, f.line) for f in resp.probable_code_path]
        exp_cp = exp["code_path"]
        totals["codepath_exact"] += 1
        if actual_cp == exp_cp:
            totals["codepath_exact_ok"] += 1
        # partial: same set of files (ignoring order) and length
        totals["codepath_partial"] += 1
        if len(actual_cp) == len(exp_cp) and {a[0] for a in actual_cp} == {e[0] for e in exp_cp}:
            totals["codepath_partial_ok"] += 1

        rows.append({
            "name": case["name"],
            "format_exp": exp["format"], "format_act": resp.log_format_detected,
            "exc_exp": exp["exception"], "exc_act": resp.exception_type,
            "msg_exp": exp["message"], "msg_act": resp.error_message,
            "status": resp.analysis_status,
            "frames": len(resp.probable_code_path),
        })

    def pct(a, b):
        return (a / b * 100) if b else 0.0

    print("\n========== M2.4 LOG ANALYSIS BASELINE ==========")
    print(f"Cases: {len(CASES)}")
    print(f"Format detection:    {totals['format_ok']}/{totals['format']} = {pct(totals['format_ok'],totals['format']):.1f}%")
    print(f"Exception type:      {totals['exception_ok']}/{totals['exception']} = {pct(totals['exception_ok'],totals['exception']):.1f}%")
    print(f"Error message:       {totals['message_ok']}/{totals['message']} = {pct(totals['message_ok'],totals['message']):.1f}%")
    print(f"Failure file:        {totals['file_ok']}/{totals['file']} = {pct(totals['file_ok'],totals['file']):.1f}%")
    print(f"Failure class:       {totals['cls_ok']}/{totals['cls']} = {pct(totals['cls_ok'],totals['cls']):.1f}%")
    print(f"Failure method:      {totals['method_ok']}/{totals['method']} = {pct(totals['method_ok'],totals['method']):.1f}%")
    print(f"Failure line:        {totals['line_ok']}/{totals['line']} = {pct(totals['line_ok'],totals['line']):.1f}%")
    print(f"Code path exact:     {totals['codepath_exact_ok']}/{totals['codepath_exact']} = {pct(totals['codepath_exact_ok'],totals['codepath_exact']):.1f}%")
    print(f"Code path partial:   {totals['codepath_partial_ok']}/{totals['codepath_partial']} = {pct(totals['codepath_partial_ok'],totals['codepath_partial']):.1f}%")
    print("\nPer-case summary:")
    for r in rows:
        print(f"  {r['name']}: fmt {r['format_act']}/{r['format_exp']} | exc {r['exc_act']}/{r['exc_exp']} | msg {r['msg_act']!r}/{r['msg_exp']!r} | status {r['status']} | frames {r['frames']}")
    print("===============================================\n")

    # Sanity assertions
    assert len(CASES) > 0
    assert totals["format"] == len(CASES)