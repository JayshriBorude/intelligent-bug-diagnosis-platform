import uuid

import pytest
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)

pytestmark = pytest.mark.integration

def _submit(title, description, severity, error_log, stack_trace):
    return client.post("/bugs", data={"title": title, "description": description, "severity": severity, "error_log": error_log, "stack_trace": stack_trace})

def test_db_timeout():
    r = _submit(f"DB timeout {uuid.uuid4()}", "Database connection timeout on dashboard", "High", "ERROR database: timeout", 'File "database.py", line 25, in create_connection\nTimeoutError: Database connection timed out')
    assert r.status_code == 200
    ctx = client.get("/bug-context/" + r.json()["bug_report"]["bug_id"]).json()
    assert ctx.get("log_analysis", {}).get("exception_type") == "TimeoutError"

def test_auth_failure():
    r = _submit(f"Auth fail {uuid.uuid4()}", "Invalid authentication token", "Critical", "ERROR auth: failed", 'File "auth.py", line 34, in authenticate_user\nPermissionError: Invalid authentication token')
    assert r.status_code == 200
    assert r.json()["bug_report"]["bug_id"]

def test_null_pointer():
    r = _submit(f"NPE {uuid.uuid4()}", "Null pointer on login", "High", "Null", 'File "login.py", line 10, in h\nAttributeError: None')

def test_api_failure():
    r = _submit(f"API 500 {uuid.uuid4()}", "API returns 500", "Medium", "ERROR api: 500", 'File "api_client.py", line 20, in call\nHTTPError: 500')

def test_file_failure():
    r = _submit(f"File proc {uuid.uuid4()}", "File processing failure", "Medium", "ERROR file: parse", 'File "file_processor.py", line 15, in process\nValueError: Invalid file')

def test_upload_txt():
    files = {"file": ("err.txt", b"TimeoutError log", "text/plain")}
    r = client.post("/bugs", data={"title": "txt", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code == 200

def test_upload_log():
    files = {"file": ("err.log", b"ERROR log", "text/plain")}
    r = client.post("/bugs", data={"title": "log", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code == 200

def test_upload_py():
    files = {"file": ("err.py", b"raise ValueError('x')", "text/x-python")}
    r = client.post("/bugs", data={"title": "py", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code == 200

def test_upload_json():
    files = {"file": ("err.json", b'{"error": "boom"}', "application/json")}
    r = client.post("/bugs", data={"title": "json", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code == 200

def test_upload_pdf():
    files = {"file": ("err.pdf", b"%PDF-1.4 fake", "application/pdf")}
    r = client.post("/bugs", data={"title": "pdf", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code in (200, 400, 500)

def test_upload_empty_and_unsupported():
    files = {"file": ("empty.txt", b"", "text/plain")}
    r = client.post("/bugs", data={"title": "empty", "description": "crash", "severity": "Medium"}, files=files)
    assert r.status_code in (200, 400)
    files2 = {"file": ("bad.exe", b"MZ", "application/octet-stream")}
    r2 = client.post("/bugs", data={"title": "bad", "description": "crash", "severity": "Medium"}, files=files2)
    assert r2.status_code in (400, 500)