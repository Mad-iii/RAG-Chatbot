---
title: Scholar RAG Agent
emoji: 📚
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# ◈ Scholar — RAG Document QA

> Upload a PDF. Ask questions in plain English. Answers are drawn from your documents, cited by excerpt and page, and the citations are checked in code.

![Python](https://img.shields.io/badge/Python-3.10+-3B5BDB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?style=flat-square&logo=fastapi&logoColor=white)
![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector_Store-orange?style=flat-square)
![Groq](https://img.shields.io/badge/Groq-gpt--oss--120b-green?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-lightgrey?style=flat-square)

---

## What is Scholar?

Scholar is a Retrieval-Augmented Generation (RAG) chatbot that lets you have a conversation with your PDF documents. It chunks and embeds your files into a persistent vector store, then retrieves the most relevant passages at query time and feeds them — with strict source constraints — to a fast LLM via Groq.

The model is instructed to answer only from the retrieved excerpts and to say so when the answer isn't there. Scholar then checks that every `[n]` citation points at an excerpt that was actually supplied, and flags answers that fail that check as unverified. It cannot check that a cited excerpt really supports the sentence it is attached to, so grounding is enforced by prompt and by citation checking, not guaranteed.

---

## How it works
PDF Upload
│
▼
┌─────────────┐     ┌──────────────────┐     ┌─────────────┐
│  ingest.py  │────▶│  ChromaDB Store  │────▶│ retriever.py│
│  pypdf +    │     │  (persistent,    │     │ top-k, max 3│
│  MiniLM     │     │   ./chroma_store)│     │ per PDF     │
└─────────────┘     └──────────────────┘     └──────┬──────┘
│
┌──────▼──────┐
│ generator.py│
│ Groq LLM    │
│ gpt-oss-120b│
└──────┬──────┘
│
Cited answer
(source + page №)
1. **Ingest** — `pypdf` extracts text page by page; text is split into 150-word overlapping chunks; `all-MiniLM-L6-v2` encodes each chunk into a 384-dim embedding stored in ChromaDB.
2. **Retrieve** — at query time, the same model embeds the question and ChromaDB returns the top-k most similar chunks with their source metadata.
3. **Generate** — chunks are numbered `[1]`, `[2]`, … and sent to `openai/gpt-oss-120b` on Groq at temperature 0 with a prompt that allows only facts stated in the excerpts, requires a `[n]` citation on each factual sentence, and gives an exact refusal sentence for questions the excerpts don't answer.
4. **Verify** — the answer's `[n]` markers are checked against the excerpts supplied. The response ends with a `status`: `grounded` (valid citations), `not_covered` (the refusal), `unverified` (no citation, or a citation to an excerpt that doesn't exist) or `no_documents`. Only the cited excerpts are listed as sources.

---

## Features

- **Checked citations** — the prompt forbids outside knowledge and requires numbered citations; the server verifies they point at real excerpts and reports a `status` with every answer
- **Multi-document support** — index several PDFs in one session; each chunk carries its filename, title, and page as metadata
- **Persistent vector store** — ChromaDB stores embeddings on disk (`./chroma_store`, or `CHROMA_PATH`). Re-uploading a changed file replaces its chunks; an unchanged file (same bytes, same title) is recognised by its hash and skipped, so restarts re-embed nothing
- **Fast inference** — Groq's hosted gpt-oss-120b delivers sub-second responses
- **Streamed responses** — answers are sent as NDJSON, word by word. The full answer is generated and verified first, so this is a display effect, not model token streaming
- **Pre-loadable docs** — drop PDFs into the `docs/` folder and they are auto-ingested on startup

---

## Project structure
RAG-Chatbot/
├── main.py           # FastAPI app — upload, query, static serving
├── ingest.py         # PDF → chunks → embeddings → ChromaDB
├── retriever.py      # Query embedding → ChromaDB top-k lookup
├── generator.py      # Context assembly → Groq LLM → cited answer
├── embedder.py       # Shared SentenceTransformer model (lazy loaded)
├── db.py             # ChromaDB client and collection singleton
├── tests/            # pytest suite (runs offline, no model download or API key)
├── eval/             # Evaluation harness, sample document and questions
├── templates/
│   └── index.html    # Frontend UI
├── static/           # Static assets (CSS, JS)
├── docs/             # (optional) drop PDFs here for auto-ingest on startup
├── Dockerfile        # Docker config for HuggingFace Spaces deployment
├── requirements.txt  # Python dependencies
└── .gitignore
---

## Quickstart

### 1. Clone the repo

```bash
git clone https://github.com/Mad-iii/RAG-Chatbot.git
cd RAG-Chatbot
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Add your Groq API key

Create a `.env` file in the project root:

```env
GROQ_API_KEY=your_groq_api_key_here
```

Get a free API key at [console.groq.com](https://console.groq.com).

### 5. Run the app

```bash
uvicorn main:app --reload
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

---

## Tests and evaluation

```bash
pip install -r requirements-dev.txt
python -m pytest                          # 52 tests, offline: fake embedder and fake LLM
python eval/run_eval.py                   # retrieval check on the bundled sample, real embedding model
GROQ_API_KEY=... python eval/run_eval.py --llm   # adds answers, citation status and refusals
```

The tests cover chunking, idempotent ingest, retrieval limits, citation verification, the HTTP API, upload validation and a path-traversal regression for `/static-doc`. The eval harness scores retrieval by the rank of the expected page and, with `--llm`, whether answers contain the expected fact, carry valid citations, and refuse unanswerable questions. The bundled sample is a 3-page made-up handbook with 10 answerable and 3 unanswerable questions, so it is a smoke test, not a benchmark. No eval numbers are reported here because the real model and the LLM were not run for this change; use `--pdf` and `--questions` for your own documents.

---

## Why 150-word chunks

all-MiniLM-L6-v2 reads at most 256 word pieces, about 150 to 190 English words, and ignores the rest of its input. The original 500-word chunks were therefore embedded from roughly their first third, and anything later in a chunk could not influence retrieval. Chunks are now 150 words (25 overlap) and retrieval returns 8 instead of 5, which keeps about the same amount of text in the prompt. This follows from the model's documented limit; it has not been measured here, because the embedding model could not be downloaded. Run `python eval/run_eval.py` on your own documents to compare.

---

## Usage

1. Click **Upload PDF** and select one or more PDF files.
2. Scholar chunks, embeds, and stores them in ChromaDB automatically.
3. Type a question in the chat input.
4. Scholar retrieves the relevant passages and streams back a cited answer with source and page number.

---

## Deployment

This app is deployed on **HuggingFace Spaces** using Docker.

Set your `GROQ_API_KEY` under **Settings → Variables and Secrets** in your Space.

---

## Configuration

| Parameter | Location | Default | Description |
|-----------|----------|---------|-------------|
| Chunk size | `ingest.py` | `150` words | Words per chunk. Sized to the embedding model's 256-word-piece window |
| Chunk overlap | `ingest.py` | `25` words | Overlap between adjacent chunks |
| Top-k retrieval | `retriever.py` | `8` | Chunks returned per query |
| Max per source | `retriever.py` | `5` | Max chunks per PDF for diversity |
| LLM model | `LLM_MODEL` env / `generator.py` | `openai/gpt-oss-120b` | Groq model ID |
| Temperature | `generator.py` | `0.0` | Deterministic as far as the API allows |
| Max upload | `MAX_UPLOAD_MB` env | `25` | Per-file upload limit |
| Embedding model | `embedder.py` | `all-MiniLM-L6-v2` | Sentence-Transformers model |

---

## Tech stack

| Layer | Library |
|-------|---------|
| Backend | [FastAPI](https://fastapi.tiangolo.com) |
| PDF parsing | [pypdf](https://pypdf.readthedocs.io) |
| Embeddings | [sentence-transformers](https://www.sbert.net) · `all-MiniLM-L6-v2` |
| Vector store | [ChromaDB](https://www.trychroma.com) (persistent) |
| LLM inference | [Groq](https://groq.com) · gpt-oss-120b |
| Deployment | [HuggingFace Spaces](https://huggingface.co/spaces) · Docker |
| Env management | [python-dotenv](https://pypi.org/project/python-dotenv) |

---

## Limitations

- Only text PDFs are supported; scanned images have no extractable text and are rejected on upload.
- Citation checking confirms a citation points at a supplied excerpt, not that the excerpt supports the claim.
- Vector stores created before this version use L2 distance; new stores use cosine. Rankings are the same for MiniLM's normalised vectors.
- Retrieval has no relevance cutoff, so unrelated questions still receive the nearest chunks; the prompt is what produces the refusal.
- The vector store is shared across all users in the deployed Space.
- Very large PDFs (500+ pages) may take a moment to index on first upload.

---

## License

MIT — free to use, modify, and distribute.
