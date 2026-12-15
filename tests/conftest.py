"""Phase A test isolation: prevent any production MongoDB connection.

This module is imported by pytest before any test module under tests/,
so the env scrub below runs before backend.main or any agent module is
imported. That ordering matters: backend.main and the agent modules call
load_dotenv(backend/.env) at import time, and backend.main pings MongoDB
at import time. A fixture would be too late to protect those imports.

MONGODB_URL is set to a present-but-empty value (not deleted): with
override=False (the load_dotenv default), dotenv will not overwrite an
existing variable, whereas a deleted variable would be re-populated from
backend/.env. With an empty URL, backend.main skips its MongoDB ping and
uses in-memory storage, and every agent store_result() falls back to its
in-memory list.

The MongoClient guard is also installed at import time (not in a
fixture): pymongo.MongoClient is replaced before any backend module can
bind it via ``from pymongo import MongoClient``. Any unexpected
MongoDB connection attempt during the test session therefore fails
loudly with AssertionError instead of reaching production.

Phase A scope only: no ChromaDB mocks, no state reset, no upload
isolation, no markers (those are Phase B/C).

Phase B adds (below, fixtures only): MongoDB context isolation,
ChromaDB isolation via an in-memory FakeChromaCollection, upload
isolation to tmp_path, and per-test state reset. Backend modules are
imported lazily inside fixtures, never at conftest module level.
"""

import os

os.environ["MONGODB_URL"] = ""

import pymongo  # noqa: E402

_REAL_MONGO_CLIENT = pymongo.MongoClient


class _GuardedMongoClient:
    """Stand-in for pymongo.MongoClient that refuses all connections."""

    def __init__(self, *args, **kwargs):
        raise AssertionError(
            "MongoClient construction blocked during tests (Phase A "
            "isolation): tests must not connect to production MongoDB. "
            "Mock the storage boundary instead."
        )


pymongo.MongoClient = _GuardedMongoClient


# ---------------------------------------------------------------------------
# Phase B: ChromaDB fakes (no backend imports at module level)
# ---------------------------------------------------------------------------

import pytest  # noqa: E402


class _FakeEmbeddings(list):
    """List-of-vectors stand-in offering the .tolist() real embeddings have."""

    def tolist(self):
        return [list(row) for row in self]


class _FakeModel:
    """Deterministic embedding model: every text maps to the same vector."""

    def encode(self, texts, normalize_embeddings=True, **kwargs):
        if isinstance(texts, str):
            return _FakeEmbeddings([[0.1] * 384])
        return _FakeEmbeddings([[0.1] * 384 for _ in texts])


class FakeChromaCollection:
    """In-memory stand-in for the ChromaDB collection.

    Implements exactly the surface production code and tests use:
    query(query_embeddings, n_results), get(ids) / get(limit, include),
    and add(ids, documents, embeddings, metadatas). Storage is a plain
    dict; no PersistentClient is ever created and no production
    ChromaDB directory is accessed.
    """

    def __init__(self):
        self._store = {}  # id -> {"document", "metadata", "embedding"}

    def add(self, ids=None, documents=None, embeddings=None, metadatas=None, **kwargs):
        ids = list(ids or [])
        for i, doc_id in enumerate(ids):
            if doc_id in self._store:
                raise Exception(f"ID {doc_id} already exists")
            self._store[doc_id] = {
                "document": documents[i] if documents else None,
                "metadata": metadatas[i] if metadatas else {},
                "embedding": embeddings[i] if embeddings else None,
            }

    def get(self, *args, ids=None, limit=None, **kwargs):
        if args and ids is None:
            ids = args[0]
        if ids is not None:
            wanted = [i for i in ids if i in self._store]
        else:
            wanted = list(self._store.keys())
            if limit is not None:
                wanted = wanted[:limit]
        return {
            "ids": wanted,
            "metadatas": [self._store[i]["metadata"] for i in wanted],
            "documents": [self._store[i]["document"] for i in wanted],
        }

    def query(self, query_embeddings=None, n_results=5, **kwargs):
        if not self._store:
            return {"ids": [[]], "metadatas": [[]], "documents": [[]], "distances": [[]]}
        query_emb = query_embeddings[0] if query_embeddings else []
        scored = []
        for doc_id, rec in self._store.items():
            emb = rec["embedding"] or []
            if emb and query_emb and len(emb) == len(query_emb):
                distance = sum((float(a) - float(b)) ** 2 for a, b in zip(query_emb, emb))
            else:
                distance = 0.0
            scored.append((distance, doc_id, rec))
        scored.sort(key=lambda item: item[0])
        top = scored[:n_results] if n_results else scored
        return {
            "ids": [[doc_id for _, doc_id, _ in top]],
            "metadatas": [[rec["metadata"] for _, _, rec in top]],
            "documents": [[rec["document"] for _, _, rec in top]],
            "distances": [[dist for dist, _, _ in top]],
        }

    def count(self):
        return len(self._store)


def _clear_list_like(owner, attr):
    value = getattr(owner, attr, None)
    if value is not None:
        try:
            value.clear()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def _phase_b_isolation(monkeypatch, tmp_path):
    """Hermetic per-test isolation (Phase B). Backend imports stay inside
    the fixture so conftest module import remains backend-free."""
    import backend.main as main_mod
    import backend.services.duplicate_detection_agent as dup_mod
    import backend.services.knowledge_base as kb_mod
    import backend.services.knowledge_ingest_service as kis_mod
    import backend.services.log_analysis_agent as log_mod
    import backend.services.remediation_agent as rem_mod
    import backend.services.root_cause_agent as rc_mod
    import backend.services.triage_agent as triage_mod
    from backend.services.orchestration_service import OrchestrationService

    def _reset_state():
        _clear_list_like(main_mod, "local_bug_reports")
        _clear_list_like(OrchestrationService, "_bug_contexts")
        _clear_list_like(OrchestrationService, "_locks")
        _clear_list_like(kis_mod, "_ingested_ids")
        for agent_cls in (
            triage_mod.TriageAgent,
            log_mod.LogAnalysisAgent,
            dup_mod.DuplicateDetectionAgent,
            rc_mod.RootCauseAgent,
            rem_mod.RemediationAgent,
        ):
            _clear_list_like(agent_cls, "_local_results")
        # Never let a real Chroma client/model survive into a test.
        for attr in ("_model", "_client", "_collection"):
            if hasattr(kb_mod, attr):
                setattr(kb_mod, attr, None)

    _reset_state()

    # 1. MongoDB context isolation: contexts live in memory only.
    monkeypatch.setattr(
        OrchestrationService, "_mongo_collection", lambda self: None
    )

    # 2. ChromaDB isolation. Agent-namespace fakes delegate to the REAL
    # search_similar_bugs, which then resolves get_model/get_collection
    # through knowledge_base globals — patched here to fakes, so no
    # PersistentClient is created and data/chroma_db is never touched.
    # Tests that patch get_model/get_collection or the agent namespace
    # themselves nest cleanly over this.
    fake_collection = FakeChromaCollection()
    real_search = kb_mod.search_similar_bugs

    def _isolated_search(query, top_k=5):
        return real_search(query, top_k=top_k)

    monkeypatch.setattr(kb_mod, "get_model", lambda: _FakeModel())
    monkeypatch.setattr(kb_mod, "get_collection", lambda: fake_collection)
    monkeypatch.setattr(kb_mod, "search_similar_bugs", _isolated_search)
    for module in (triage_mod, dup_mod, rc_mod, rem_mod):
        if hasattr(module, "search_similar_bugs"):
            monkeypatch.setattr(module, "search_similar_bugs", _isolated_search)
    if hasattr(triage_mod, "get_collection"):
        monkeypatch.setattr(triage_mod, "get_collection", lambda: fake_collection)

    # 3. Upload isolation: POST /bugs writes only under tmp_path.
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main_mod, "UPLOAD_DIR", upload_dir)

    yield

    _reset_state()
