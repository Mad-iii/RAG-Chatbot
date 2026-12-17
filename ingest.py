import hashlib
import os

from pypdf import PdfReader

from db import get_collection
from embedder import get_embed_model


# all-MiniLM-L6-v2 reads at most 256 word pieces (roughly 150-190 English words) and silently drops
# the rest, so chunks must be about that size or the end of every chunk is invisible to retrieval.
CHUNK_WORDS = 150
CHUNK_OVERLAP = 25


def chunk_text(text, chunk_size=CHUNK_WORDS, overlap=CHUNK_OVERLAP):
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


_JUNK_TITLES = {"anonymous", "untitled", "unknown", "title", "document", "none", "null"}


def _usable_title(raw):
    """PDF metadata titles are often placeholders ("(anonymous)", "Microsoft Word - x.docx")."""
    t = raw.strip().strip("()[]").strip().lower()
    return bool(t) and t not in _JUNK_TITLES and not t.startswith("microsoft word") and not t.endswith((".docx", ".doc"))


def ingest_pdf(pdf_path, title_override=None, display_name=None):
    """Index a PDF and return the number of chunks stored.

    display_name is the name shown in citations (an uploaded file's own name, not its temp path).
    Re-ingesting a file with the same name replaces its earlier chunks instead of duplicating them.
    """
    filename = os.path.basename(display_name or pdf_path)
    with open(pdf_path, "rb") as f:
        file_hash = hashlib.sha256(f.read()).hexdigest()

    # Unchanged file already indexed under this name: skip the PDF parsing and embedding.
    collection = get_collection()
    existing = collection.get(where={"source": filename}, limit=1, include=["metadatas"])
    same_file = bool(existing["ids"]) and existing["metadatas"][0].get("file_hash") == file_hash
    same_title = title_override is None or (same_file and existing["metadatas"][0].get("title") == title_override)
    if same_file and same_title:
        n = len(collection.get(where={"source": filename}, include=[])["ids"])
        print(f"[OK] {filename} unchanged ({n} chunks), skipped")
        return n

    reader = PdfReader(pdf_path)

    if title_override:
        title = title_override
    else:
        raw_title = ((reader.metadata or {}).get("/Title") or "").strip()
        title = raw_title if _usable_title(raw_title) else os.path.splitext(filename)[0]

    docs, metas, ids = [], [], []
    for page_num, page in enumerate(reader.pages, start=1):
        for j, chunk in enumerate(chunk_text(page.extract_text() or "")):
            docs.append(chunk)
            metas.append({"source": filename, "page": page_num, "title": title, "file_hash": file_hash})
            ids.append(f"{filename}_p{page_num}_{j}")

    collection.delete(where={"source": filename})
    if not docs:
        print(f"[WARN] No extractable text in {filename} (scanned PDF?)")
        return 0

    embeddings = get_embed_model().encode(docs, batch_size=64, show_progress_bar=False).tolist()
    collection.upsert(documents=docs, embeddings=embeddings, metadatas=metas, ids=ids)
    print(f"[OK] Ingested {len(docs)} chunks from {filename} (title: {title})")
    return len(docs)


if __name__ == "__main__":
    for f in os.listdir("./docs"):
        if f.lower().endswith(".pdf"):
            ingest_pdf(f"./docs/{f}")
