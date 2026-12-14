import os
from pathlib import Path

# Force PyTorch backend for Transformers before any library imports
os.environ["USE_TF"] = "0"
os.environ["USE_FLAX"] = "0"
os.environ["USE_TORCH"] = "1"

# If the model weights are already cached locally, avoid network retry delays
_cache_dir = Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2"
if _cache_dir.exists():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Resolve absolute path to project data/chroma_db directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]
CHROMA_DB_PATH = PROJECT_ROOT / "data" / "chroma_db"

_model = None
_client = None
_collection = None


def get_model():
    """Lazily load the SentenceTransformer model on demand."""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def get_collection():
    """Lazily connect to ChromaDB and get the existing historical_bug_reports collection."""
    global _client, _collection
    if _collection is None:
        import chromadb
        _client = chromadb.PersistentClient(path=str(CHROMA_DB_PATH))
        # Reuse existing collection with 21,500 records; never create a replacement
        _collection = _client.get_collection(name="historical_bug_reports")
    return _collection


def search_similar_bugs(query: str, top_k: int = 5):
    """Search historical bug reports using semantic similarity."""
    model = get_model()
    collection = get_collection()

    # Generate query embedding
    query_embedding = model.encode(
        query,
        normalize_embeddings=True
    ).tolist()

    # Search historical bug reports
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k
    )

    similar_bugs = []

    for i in range(len(results["ids"][0])):
        meta = results["metadatas"][0][i] or {}
        similar_bugs.append({
            "bug_id": meta.get("bug_id"),
            "project": meta.get("source_project"),
            "component": meta.get("component"),
            "severity": meta.get("severity"),
            "priority": meta.get("priority"),
            "description": results["documents"][0][i],
            "distance": results["distances"][0][i],
            "root_cause": meta.get("root_cause"),
            "resolution": meta.get("resolution"),
            "resolution_status": meta.get("resolution_status"),
            "source": meta.get("source"),
            "source_project": meta.get("source_project"),
        })

    return similar_bugs
