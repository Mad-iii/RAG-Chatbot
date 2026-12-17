from db import get_collection
from embedder import get_embed_model


def retrieve(query, top_k=5, max_per_source=3):
    """Return up to top_k (chunk, metadata) pairs, at most max_per_source from any one PDF.

    metadata includes "distance" (cosine distance on new stores; smaller is closer).
    """
    collection = get_collection()
    total = collection.count()
    if total == 0:
        return []

    query_embedding = get_embed_model().encode([query]).tolist()
    # fetch more than needed so we can diversify across sources
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=min(top_k * 4, total),
        include=["documents", "metadatas", "distances"],
    )

    seen, picked = {}, []
    for chunk, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
        src = meta["source"]
        if seen.get(src, 0) >= max_per_source:
            continue
        seen[src] = seen.get(src, 0) + 1
        picked.append((chunk, {**meta, "distance": round(float(dist), 4)}))
        if len(picked) == top_k:
            break
    return picked
