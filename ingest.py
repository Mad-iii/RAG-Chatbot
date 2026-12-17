import os

from pypdf import PdfReader

from db import get_collection
from embedder import get_embed_model


def chunk_text(text, chunk_size=500, overlap=50):
    """Split text into word chunks of chunk_size words, each sharing `overlap` words with the previous."""
    if chunk_size <= 0 or not 0 <= overlap < chunk_size:
        raise ValueError("need chunk_size > 0 and 0 <= overlap < chunk_size")
    words = text.split()
    chunks = []
    for i in range(0, len(words), chunk_size - overlap):
        chunk = " ".join(words[i:i + chunk_size])
        if chunk:
            chunks.append(chunk)
        if i + chunk_size >= len(words):
            break   # the last chunk reached the end; don't emit a tail made only of overlap
    return chunks


def ingest_pdf(pdf_path, title_override=None, display_name=None):
    """Index a PDF and return the number of chunks stored.

    display_name is the name shown in citations (an uploaded file's own name, not its temp path).
    Re-ingesting a file with the same name replaces its earlier chunks instead of duplicating them.
    """
    reader = PdfReader(pdf_path)
    filename = os.path.basename(display_name or pdf_path)

    if title_override:
        title = title_override
    else:
        raw_title = ((reader.metadata or {}).get("/Title") or "").strip()
        title = raw_title if raw_title else os.path.splitext(filename)[0]

    docs, metas, ids = [], [], []
    for page_num, page in enumerate(reader.pages, start=1):
        for j, chunk in enumerate(chunk_text(page.extract_text() or "")):
            docs.append(chunk)
            metas.append({"source": filename, "page": page_num, "title": title})
            ids.append(f"{filename}_p{page_num}_{j}")

    collection = get_collection()
    collection.delete(where={"source": filename})
    if not docs:
        print(f"[WARN] No extractable text in {filename} (scanned PDF?)")
        return 0

    embeddings = get_embed_model().encode(docs).tolist()
    collection.upsert(documents=docs, embeddings=embeddings, metadatas=metas, ids=ids)
    print(f"[OK] Ingested {len(docs)} chunks from {filename} (title: {title})")
    return len(docs)


if __name__ == "__main__":
    for f in os.listdir("./docs"):
        if f.lower().endswith(".pdf"):
            ingest_pdf(f"./docs/{f}")
