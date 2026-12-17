import glob
import json
import os
import tempfile
from contextlib import asynccontextmanager
from typing import List

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

load_dotenv()

from generator import generate_answer
from ingest import ingest_pdf
from retriever import retrieve

DOCS_DIR = "docs"
MAX_UPLOAD_BYTES = int(float(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024)
FAILED_ANSWER = "Sorry, the answer service failed. Please try again."


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Re-ingesting is idempotent: chunks have stable ids and replace earlier ones.
    if os.path.isdir(DOCS_DIR):
        for pdf_path in glob.glob(os.path.join(DOCS_DIR, "*.pdf")):
            try:
                ingest_pdf(pdf_path)
                print(f"[Scholar] Pre-loaded: {os.path.basename(pdf_path)}")
            except Exception as e:
                print(f"[Scholar] Failed to pre-load {pdf_path}: {e}")
    yield


app = FastAPI(title="Scholar", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/default-docs")
async def default_docs():
    if not os.path.isdir(DOCS_DIR):
        return JSONResponse({"docs": []})
    return JSONResponse({"docs": [{"filename": os.path.basename(p)}
                                  for p in sorted(glob.glob(os.path.join(DOCS_DIR, "*.pdf")))]})


@app.get("/static-doc")
async def static_doc(filename: str):
    # Only plain PDF names inside DOCS_DIR: no path separators, no ".." tricks.
    if filename != os.path.basename(filename) or not filename.lower().endswith(".pdf"):
        raise HTTPException(404, "File not found")
    root = os.path.realpath(DOCS_DIR)
    path = os.path.realpath(os.path.join(root, filename))
    if os.path.dirname(path) != root or not os.path.isfile(path):
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="application/pdf")


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@app.get("/", response_class=HTMLResponse)
async def root():
    with open("templates/index.html", encoding="utf-8") as f:
        return f.read()


@app.post("/upload")
async def upload(files: List[UploadFile] = File(...), titles: str = Form("")):
    try:
        title_map = json.loads(titles) if titles else {}
        if not isinstance(title_map, dict):
            title_map = {}
    except ValueError:
        title_map = {}

    ingested = []
    for file in files:
        name = os.path.basename((file.filename or "").replace("\\", "/"))
        if not name.lower().endswith(".pdf"):
            raise HTTPException(400, f"{name or 'file'} is not a PDF")
        content = await file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"{name} is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        try:
            n = ingest_pdf(tmp_path, title_override=title_map.get(file.filename), display_name=name)
        except Exception:
            raise HTTPException(400, f"{name} could not be read as a PDF")
        finally:
            os.unlink(tmp_path)
        if n == 0:
            raise HTTPException(422, f"{name} has no extractable text (it may be a scanned image)")
        ingested.append(name)
    return JSONResponse({"ingested": ingested})


@app.post("/query")
def query(req: QueryRequest):
    """Answer a question. The answer is generated in full and verified before it is streamed,
    so the streaming is word by word for the UI, not token by token from the model."""
    chunks = retrieve(req.question)
    try:
        result = generate_answer(req.question, chunks)
    except Exception as e:
        print(f"[Scholar] generation failed: {type(e).__name__}: {e}")
        result = {"answer": FAILED_ANSWER, "cited": [], "invalid_citations": [], "status": "error"}

    # Sources: the excerpts the answer cites. If it cited none, show what was retrieved,
    # flagged by the status so the UI can say the answer is unverified.
    # Each source is prefixed with the excerpt number the answer's [n] markers refer to.
    numbered = [(i, chunks[i - 1][1]) for i in result["cited"]]
    if not numbered and result["status"] not in ("not_covered", "no_documents", "error"):
        numbered = [(i, meta) for i, (_, meta) in enumerate(chunks, start=1)]
    sources = [f"{i} · {meta.get('title', meta['source'])} · p{meta['page']}" for i, meta in numbered]

    def stream():
        words = result["answer"].split(" ")
        for i, word in enumerate(words):
            yield json.dumps({"token": word + ("" if i == len(words) - 1 else " ")}) + "\n"
        yield json.dumps({"done": True, "sources": sources, "status": result["status"]}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")
