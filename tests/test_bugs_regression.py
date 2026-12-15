"""Permanent regression tests for GET /bugs (and adjacent core routes).

Background: the GET /bugs handler in backend/main.py was accidentally
deleted while editing the tail of that file. The handler was the last
definition before EOF, so inserting the ``if __name__ == "__main__"``
block silently replaced it. FastAPI then returned 405 for GET /bugs and
previously submitted MongoDB records disappeared from the frontend.

These tests guard against a recurrence. They are fully isolated:

- ``backend.main.collection`` is replaced with a FakeCollection via
  monkeypatch; the real MongoDB ``bug_reports`` collection is only
  *read* at import time (connection ping) and never written to.
- FakeCollection.insert_one raises AssertionError, so any accidental
  write path fails loudly instead of touching production data.
- No test performs a successful POST /bugs. The only POST exercised is
  a validation-failure request (422 before the handler runs).
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
from backend.main import app

client = TestClient(app)

pytestmark = pytest.mark.integration

FAKE_DOCS = [
    {
        "bug_id": "regression-bug-001",
        "title": "Regression bug one",
        "description": "First fake regression document.",
        "severity": "High",
        "error_log": "ValueError: fake",
        "stack_trace": 'File "fake.py", line 1, in f\nValueError: fake',
        "file_path": None,
        "created_at": "2026-12-15T00:00:00+00:00",
        "status": "Submitted",
    },
    {
        "bug_id": "regression-bug-002",
        "title": "Regression bug two",
        "description": "Second fake regression document.",
        "severity": "Low",
        "error_log": "",
        "stack_trace": "",
        "file_path": None,
        "created_at": "2026-12-15T00:01:00+00:00",
        "status": "Submitted",
    },
]


class FakeCollection:
    """Minimal stand-in for the pymongo ``bug_reports`` collection.

    Records every ``find`` call so tests can assert the exact query the
    handler issues, and refuses all writes.
    """

    def __init__(self, docs):
        self._docs = docs
        self.find_calls = []

    def find(self, query=None, projection=None):
        self.find_calls.append((query, projection))
        # Return copies, as pymongo does.
        return iter([dict(doc) for doc in self._docs])

    def insert_one(self, doc):  # pragma: no cover - only hit on regression
        raise AssertionError(
            "Real MongoDB must never be written to by these tests."
        )


def _routes_for(path):
    methods = set()
    for route in app.routes:
        if getattr(route, "path", None) == path:
            methods |= set(getattr(route, "methods", set()) or set())
    return methods


# ---------------------------------------------------------------------------
# Route registration (the direct regression guard)
# ---------------------------------------------------------------------------

def test_get_bugs_route_is_registered():
    assert "GET" in _routes_for("/bugs")


def test_post_bugs_route_remains_registered():
    # POST /bugs must survive alongside GET /bugs (no route overwriting).
    assert "POST" in _routes_for("/bugs")


def test_health_route_is_registered():
    assert "GET" in _routes_for("/health")


def test_core_routes_present_together():
    # Deleting any core handler from backend/main.py fails here, even if
    # the corresponding HTTP-level test below is not reached first.
    assert _routes_for("/bugs") >= {"GET", "POST"}
    assert "GET" in _routes_for("/health")
    assert "GET" in _routes_for("/")


# ---------------------------------------------------------------------------
# GET /bugs behaviour with a mocked MongoDB collection
# ---------------------------------------------------------------------------

def test_get_bugs_returns_200_not_405(monkeypatch):
    fake = FakeCollection(FAKE_DOCS)
    monkeypatch.setattr(main_mod, "collection", fake)

    response = client.get("/bugs")

    assert response.status_code == 200
    assert response.status_code != 405


def test_get_bugs_returns_expected_json_structure(monkeypatch):
    fake = FakeCollection(FAKE_DOCS)
    monkeypatch.setattr(main_mod, "collection", fake)

    response = client.get("/bugs")

    assert response.status_code == 200
    data = response.json()
    assert set(data.keys()) >= {"total", "bug_reports"}
    assert data["total"] == 2
    assert isinstance(data["bug_reports"], list)
    assert data["total"] == len(data["bug_reports"])
    assert data["bug_reports"] == FAKE_DOCS
    # Mongo documents must not leak the internal _id field.
    assert all("_id" not in doc for doc in data["bug_reports"])


def test_get_bugs_queries_bug_reports_collection_correctly(monkeypatch):
    fake = FakeCollection(FAKE_DOCS)
    monkeypatch.setattr(main_mod, "collection", fake)

    response = client.get("/bugs")

    assert response.status_code == 200
    # Exactly one read of the whole collection, _id projected out:
    # collection.find({}, {"_id": 0})
    assert fake.find_calls == [({}, {"_id": 0})]


def test_get_bugs_empty_collection(monkeypatch):
    monkeypatch.setattr(main_mod, "collection", FakeCollection([]))

    response = client.get("/bugs")

    assert response.status_code == 200
    assert response.json() == {"total": 0, "bug_reports": []}


def test_get_bugs_falls_back_to_in_memory_reports(monkeypatch):
    monkeypatch.setattr(main_mod, "collection", None)
    monkeypatch.setattr(main_mod, "local_bug_reports", list(FAKE_DOCS))

    response = client.get("/bugs")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == len(FAKE_DOCS)
    assert data["bug_reports"] == FAKE_DOCS


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------

def test_health_returns_200():
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "Running"
    assert body["message"] == "Backend is running"


# ---------------------------------------------------------------------------
# POST /bugs liveness without inserting records
# ---------------------------------------------------------------------------

def test_post_bugs_validation_rejects_missing_fields_without_insert(monkeypatch):
    # Missing required form fields -> 422 from FastAPI validation, before
    # the handler (and therefore before any insert) runs. The fake
    # collection raises on insert_one, proving nothing was written.
    monkeypatch.setattr(main_mod, "collection", FakeCollection(FAKE_DOCS))

    response = client.post("/bugs", data={})

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Frontend/backend contract
# ---------------------------------------------------------------------------

def test_frontend_load_bug_list_contract(monkeypatch):
    """Mirror what loadBugList() in backend/static/index.html does.

    The frontend (index.html:518) calls ``api('/bugs')`` and reads
    ``r.bug_reports``, then uses each item's bug_id/title/description/
    severity (index.html:520-531) and total count for the dashboard.
    """
    monkeypatch.setattr(main_mod, "collection", FakeCollection(FAKE_DOCS))

    response = client.get("/bugs")
    assert response.status_code == 200

    # Simulate the frontend's consumption of the payload.
    bugs = response.json().get("bug_reports") or []
    assert isinstance(bugs, list)
    assert len(bugs) == response.json()["total"]
    for bug in bugs:
        for field in ("bug_id", "title", "description", "severity"):
            assert field in bug
            assert bug[field] is not None


def test_frontend_still_consumes_get_bugs_contract():
    """Guard the other side of the contract: the shipped frontend must
    keep fetching GET /bugs and reading ``bug_reports``. If either side
    changes shape, this test fails and forces both to be updated together.
    """
    index_html = (
        Path(__file__).resolve().parents[1]
        / "backend"
        / "static"
        / "index.html"
    ).read_text(encoding="utf-8")

    assert "api('/bugs')" in index_html
    assert ".bug_reports" in index_html
