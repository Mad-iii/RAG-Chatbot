import json

import pytest
from fastapi.testclient import TestClient

from generator import NOT_COVERED
from tests.conftest import make_pdf

PAGES = [["The reactor core runs at 300 degrees."], ["Staff lunch is served at noon."]]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import main
    docs = tmp_path / "docs"
    docs.mkdir()
    monkeypatch.setattr(main, "DOCS_DIR", str(docs))
    (tmp_path / "secret.txt").write_text("top secret")
    with TestClient(main.app) as c:
        c.docs = docs
        c.root = tmp_path
        yield c


def upload(client, name="plant.pdf", data=None, **kw):
    data = make_pdf(PAGES) if data is None else data
    return client.post("/upload", files=[("files", (name, data, "application/pdf"))], **kw)


def ask(client, q):
    r = client.post("/query", json={"question": q})
    lines = [json.loads(x) for x in r.text.splitlines()]
    text = "".join(x["token"] for x in lines if "token" in x)
    return r, text, lines[-1]


def test_upload_then_query_cites_the_page(client, fake_llm):
    assert upload(client).json() == {"ingested": ["plant.pdf"]}
    fake_llm("The core runs at 300 degrees [1].")
    r, text, done = ask(client, "What temperature does the reactor core run at?")
    assert r.headers["content-type"].startswith("application/x-ndjson")
    assert text == "The core runs at 300 degrees [1]."
    assert done["done"] and done["status"] == "grounded"
    assert done["sources"] == ["1 · plant · p1"]


def test_sources_show_only_the_cited_excerpt(client, fake_llm):
    upload(client)
    fake_llm("Lunch is at noon [2].")   # excerpt order depends on similarity; cite whichever is 2nd
    _, _, done = ask(client, "reactor core temperature and lunch")
    assert len(done["sources"]) == 1


def test_not_covered_has_no_sources(client, fake_llm):
    upload(client)
    fake_llm(NOT_COVERED)
    _, text, done = ask(client, "Who founded the plant?")
    assert text == NOT_COVERED and done["sources"] == [] and done["status"] == "not_covered"


def test_uncited_answer_is_flagged_unverified_with_retrieved_sources(client, fake_llm):
    upload(client)
    fake_llm("It runs at 300 degrees.")
    _, _, done = ask(client, "core temperature")
    assert done["status"] == "unverified" and done["sources"]


def test_query_with_nothing_indexed(client, fake_llm):
    fake_llm("unused")
    _, text, done = ask(client, "anything")
    assert "No documents" in text and done["status"] == "no_documents"


def test_generation_failure_is_reported_not_a_500(client, monkeypatch):
    import generator
    upload(client)

    def boom():
        raise RuntimeError("GROQ_API_KEY is not set")
    monkeypatch.setattr(generator, "_get_client", boom)
    r, text, done = ask(client, "core temperature")
    assert r.status_code == 200 and "failed" in text and done["status"] == "error"


@pytest.mark.parametrize("body", [{"question": ""}, {"question": "x" * 2001}, {}])
def test_bad_questions_rejected(client, body):
    assert client.post("/query", json=body).status_code == 422


def test_upload_rejects_non_pdf_and_corrupt_pdf(client):
    assert upload(client, "notes.txt", b"hello").status_code == 400
    assert upload(client, "bad.pdf", b"not a pdf at all").status_code == 400


def test_upload_rejects_pdf_without_text(client):
    assert upload(client, "blank.pdf", make_pdf([[]])).status_code == 422


def test_upload_rejects_oversized_file(client, monkeypatch):
    import main
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 100)
    assert upload(client).status_code == 413


def test_upload_uses_client_filename_not_temp_name(client, fake_llm):
    upload(client, name="My Report.pdf")
    fake_llm("Core at 300 [1].")
    _, _, done = ask(client, "reactor core")
    assert done["sources"][0].startswith("1 · My Report")


def test_upload_titles_map(client, fake_llm):
    r = client.post("/upload", files=[("files", ("plant.pdf", make_pdf(PAGES), "application/pdf"))],
                    data={"titles": json.dumps({"plant.pdf": "Plant Manual"})})
    assert r.status_code == 200
    fake_llm("Core at 300 [1].")
    _, _, done = ask(client, "reactor core")
    assert done["sources"][0].startswith("1 · Plant Manual")


# --- static-doc: path traversal ---------------------------------------------
def test_static_doc_serves_a_pdf_in_docs(client):
    (client.docs / "a.pdf").write_bytes(make_pdf(PAGES))
    r = client.get("/static-doc", params={"filename": "a.pdf"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


@pytest.mark.parametrize("name", ["../secret.txt", "..%2Fsecret.txt", "/etc/passwd", "../docs/a.pdf",
                                  "secret.txt", "a/../a.pdf", "..\\secret.txt"])
def test_static_doc_refuses_anything_outside_docs(client, name):
    (client.docs / "a.pdf").write_bytes(make_pdf(PAGES))
    assert client.get("/static-doc", params={"filename": name}).status_code == 404


def test_startup_preloads_docs_without_duplicates(tmp_path, monkeypatch):
    import main
    from db import get_collection
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.pdf").write_bytes(make_pdf(PAGES))
    monkeypatch.setattr(main, "DOCS_DIR", str(docs))
    for _ in range(2):   # two "restarts"
        with TestClient(main.app):
            pass
    assert get_collection().count() == 2


def test_fullwidth_bracket_citations_are_accepted_and_rewritten(client, fake_llm):
    upload(client)
    fake_llm("The core runs at 300 degrees\u30101\u3011.")
    _, text, done = ask(client, "reactor core")
    assert done["status"] == "grounded" and text == "The core runs at 300 degrees[1]."
