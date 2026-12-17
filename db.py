import os

_client = None
_collection = None

COLLECTION = "rag_docs"


def get_collection():
    """Return the shared ChromaDB collection, opening the client only once.

    The path comes from CHROMA_PATH (default ./chroma_store). A new collection uses cosine
    distance; a store created by an older version keeps whatever distance it was built with.
    """
    global _client, _collection
    if _collection is None:
        import chromadb
        _client = chromadb.PersistentClient(
            path=os.getenv("CHROMA_PATH", "./chroma_store"),
            settings=chromadb.Settings(anonymized_telemetry=False),
        )
        _collection = _client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
    return _collection


def reset():
    """Forget the cached client (used by tests)."""
    global _client, _collection
    _client = _collection = None
