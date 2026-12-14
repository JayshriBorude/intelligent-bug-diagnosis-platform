"""Knowledge Base Growth ingestion service (Milestone 4.2). Adds approved resolved bugs to ChromaDB."""

from datetime import datetime, timezone
from typing import Dict, List

from backend.services.schemas import KnowledgeIngestRequest

RESOLVED = {"resolved", "fixed", "verified"}

_ingested_ids = set()

def validate(req: KnowledgeIngestRequest) -> Dict:
    errors = []
    if not req.bug_id or not req.bug_id.strip():
        errors.append("bug_id required")
    if not req.description or not req.description.strip():
        errors.append("description required")
    if not req.component or not req.component.strip():
        errors.append("component required")
    if (req.resolution_status or "").strip().lower() not in RESOLVED:
        errors.append("resolution_status must be resolved (resolved/fixed/verified)")
    if not req.confirmed_fix or not req.confirmed_fix.strip():
        errors.append("confirmed_fix required")
    if not req.root_cause or not req.root_cause.strip():
        errors.append("root_cause required")
    if not req.resolution or not req.resolution.strip():
        errors.append("resolution required")
    if not req.approved:
        errors.append("explicit approval required")
    already = req.bug_id in _ingested_ids
    warning = None
    if not errors:
        try:
            from backend.services.knowledge_base import search_similar_bugs, get_collection
            coll = get_collection()
            try:
                existing = coll.get([req.bug_id])
                if existing and existing.get("ids"):
                    already = True
            except Exception:
                pass
            hits = search_similar_bugs(req.description, top_k=1) or []
            if hits:
                from backend.services.duplicate_detection_agent import _l2_to_cosine
                sim = _l2_to_cosine(hits[0].get("distance", 2.0))
                if sim >= 0.95:
                    warning = f"Very similar to historical {hits[0].get('bug_id')} (similarity {sim:.2f}); verify this is a distinct issue."
        except Exception:
            pass
    return {"valid": len(errors) == 0, "errors": errors, "already_ingested": already, "semantic_warning": warning}

def ingest(req: KnowledgeIngestRequest) -> Dict:
    v = validate(req)
    if not v["valid"]:
        return {"ingested": False, "bug_id": req.bug_id, "status": "rejected", "message": "; ".join(v["errors"])}
    if v["already_ingested"]:
        return {"ingested": False, "bug_id": req.bug_id, "status": "already_ingested", "message": "bug_id already indexed"}
    try:
        from backend.services.knowledge_base import get_model, get_collection
        model = get_model()
        coll = get_collection()
        text = (req.description or "").strip()
        emb = model.encode([text], normalize_embeddings=True).tolist()
        meta = {
            "bug_id": req.bug_id,
            "source_project": "m42_curated",
            "component": req.component,
            "severity": req.severity or "Unknown",
            "priority": req.priority or "",
            "root_cause": req.root_cause,
            "resolution": (req.resolution or "")[:500],
            "resolution_status": req.resolution_status,
            "source": "m42_curated",
        }
        coll.add(ids=[req.bug_id], documents=[text], embeddings=emb, metadatas=[meta])
        _ingested_ids.add(req.bug_id)
        return {"ingested": True, "bug_id": req.bug_id, "status": "ingested", "message": "Indexed to historical_bug_reports"}
    except Exception as e:
        return {"ingested": False, "bug_id": req.bug_id, "status": "failed", "message": str(e)[:200]}

def list_records(limit: int = 50) -> List[Dict]:
    try:
        from backend.services.knowledge_base import get_collection
        coll = get_collection()
        res = coll.get(limit=limit, include=["metadatas", "documents"])
        ids = res.get("ids") or []
        metas = res.get("metadatas") or []
        docs = res.get("documents") or []
        out = []
        for i, bid in enumerate(ids):
            if i < len(_ingested_ids) or bid in _ingested_ids or (metas[i].get("source") == "m42_curated" if i < len(metas) and metas[i] else False):
                out.append({"id": bid, "metadata": metas[i] if i < len(metas) else {}, "description": (docs[i][:120] if i < len(docs) and docs[i] else "")})
        # fallback: return curated only
        return out
    except Exception:
        return []