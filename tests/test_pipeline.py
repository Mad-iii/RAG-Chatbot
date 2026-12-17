import pytest

from db import get_collection
from generator import NOT_COVERED, generate_answer, verify_citations
from ingest import chunk_text, ingest_pdf
from retriever import retrieve

PAGES = [["The reactor core runs at 300 degrees.", "Coolant flows through pipe seven."],
         ["Staff lunch is served at noon in the cafeteria."]]


# --- chunking ---------------------------------------------------------------
def test_chunks_overlap_and_cover_everything():
    words = [f"w{i}" for i in range(1200)]
    chunks = chunk_text(" ".join(words), chunk_size=500, overlap=50)
    assert [len(c.split()) for c in chunks] == [500, 500, 300]
    assert chunks[0].split()[-50:] == chunks[1].split()[:50]
    assert " ".join(words[-5:]) in chunks[-1]


def test_no_tail_chunk_made_only_of_overlap():
    chunks = chunk_text(" ".join(f"w{i}" for i in range(500)), 500, 50)
    assert len(chunks) == 1
    assert len(chunk_text(" ".join(f"w{i}" for i in range(520)), 500, 50)) == 2


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (10, -1)])
def test_bad_chunk_parameters_raise(size, overlap):
    with pytest.raises(ValueError):
        chunk_text("a b c", size, overlap)


def test_empty_text_gives_no_chunks():
    assert chunk_text("   ") == []


# --- ingest -----------------------------------------------------------------
def test_ingest_stores_page_and_source(pdf_file):
    n = ingest_pdf(pdf_file(PAGES, "plant.pdf"))
    assert n == 2
    metas = get_collection().get()["metadatas"]
    assert {(m["source"], m["page"]) for m in metas} == {("plant.pdf", 1), ("plant.pdf", 2)}


def test_ingest_twice_does_not_duplicate(pdf_file):
    path = pdf_file(PAGES, "plant.pdf")
    ingest_pdf(path)
    ingest_pdf(path)
    assert get_collection().count() == 2


def test_reingest_replaces_old_chunks(pdf_file):
    ingest_pdf(pdf_file(PAGES, "plant.pdf"))
    ingest_pdf(pdf_file([["Only one page now."]], "plant.pdf"))
    assert get_collection().count() == 1


def test_display_name_overrides_temp_path(pdf_file):
    ingest_pdf(pdf_file(PAGES, "tmp8f3a.pdf"), display_name="Annual Report.pdf")
    assert {m["source"] for m in get_collection().get()["metadatas"]} == {"Annual Report.pdf"}


def test_pdf_without_text_returns_zero(pdf_file):
    assert ingest_pdf(pdf_file([[]], "blank.pdf")) == 0


# --- retrieval --------------------------------------------------------------
def test_retrieve_on_empty_store_returns_nothing():
    assert retrieve("anything") == []


def test_retrieve_finds_the_right_page(pdf_file):
    ingest_pdf(pdf_file(PAGES, "plant.pdf"))
    (chunk, meta), *_ = retrieve("What time is lunch served in the cafeteria?")
    assert meta["page"] == 2 and "noon" in chunk and "distance" in meta


def test_retrieve_honours_top_k(pdf_file):
    ingest_pdf(pdf_file([[f"topic {i} text about cats"] for i in range(10)], "many.pdf"))
    assert len(retrieve("cats", top_k=3)) == 3


def test_max_per_source_limits_one_pdf(pdf_file):
    ingest_pdf(pdf_file([[f"cats page {i}"] for i in range(6)], "a.pdf"))
    ingest_pdf(pdf_file([["cats elsewhere"]], "b.pdf"))
    got = retrieve("cats", top_k=5, max_per_source=2)
    assert sum(m["source"] == "a.pdf" for _, m in got) == 2
    assert any(m["source"] == "b.pdf" for _, m in got)


# --- citations and generation ----------------------------------------------
def test_verify_citations_separates_real_from_invented():
    assert verify_citations("A [1]. B [2][3]. C [1, 2].", 3) == ([1, 2, 3], [])
    assert verify_citations("A [1]. B [7].", 3) == ([1], [7])
    assert verify_citations("No citations here.", 3) == ([], [])
    assert verify_citations("Array a[0] is odd.", 3) == ([], [0])


CHUNKS = [("Core runs at 300 degrees.", {"source": "plant.pdf", "page": 1, "title": "Plant"}),
          ("Lunch is at noon.", {"source": "plant.pdf", "page": 2, "title": "Plant"})]


def test_generate_with_no_chunks_does_not_call_the_model(fake_llm):
    client = fake_llm("should not be used")
    out = generate_answer("anything", [])
    assert out["status"] == "no_documents" and client.calls == []


def test_grounded_answer(fake_llm):
    fake_llm("The core runs at 300 degrees [1].")
    out = generate_answer("core temperature?", CHUNKS)
    assert out["status"] == "grounded" and out["cited"] == [1]


def test_not_covered(fake_llm):
    fake_llm(NOT_COVERED)
    assert generate_answer("who founded it?", CHUNKS)["status"] == "not_covered"


@pytest.mark.parametrize("reply", ["It runs at 300 degrees.", "It runs hot [5]."])
def test_uncited_or_invented_citation_is_unverified(fake_llm, reply):
    fake_llm(reply)
    assert generate_answer("core temperature?", CHUNKS)["status"] == "unverified"


def test_prompt_numbers_excerpts_with_page(fake_llm):
    client = fake_llm("x [1]")
    generate_answer("q", CHUNKS)
    user = client.calls[0][-1]["content"]
    assert "[1] (Plant, page 1)" in user and "[2] (Plant, page 2)" in user


def test_missing_api_key_raises_clear_error(monkeypatch):
    import generator
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(generator, "_client", None)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        generator._get_client()


# --- efficiency: unchanged files are not re-embedded ------------------------
class CountingEmbedder:
    def __init__(self, inner):
        self.inner, self.texts_encoded = inner, 0

    def encode(self, texts, **kw):
        self.texts_encoded += len(texts)
        return self.inner.encode(texts)


def test_unchanged_file_is_not_reembedded(pdf_file, monkeypatch):
    import embedder
    counter = CountingEmbedder(embedder._model)
    monkeypatch.setattr(embedder, "_model", counter)
    path = pdf_file(PAGES, "plant.pdf")
    assert ingest_pdf(path) == 2
    assert counter.texts_encoded == 2
    assert ingest_pdf(path) == 2          # second call: same bytes, same name
    assert counter.texts_encoded == 2     # nothing was embedded again
    assert get_collection().count() == 2


def test_changed_file_is_reembedded(pdf_file, monkeypatch):
    import embedder
    counter = CountingEmbedder(embedder._model)
    monkeypatch.setattr(embedder, "_model", counter)
    ingest_pdf(pdf_file(PAGES, "plant.pdf"))
    ingest_pdf(pdf_file([["Completely different text now."]], "plant.pdf"))
    assert counter.texts_encoded == 3 and get_collection().count() == 1


def test_new_title_forces_reindex(pdf_file):
    path = pdf_file(PAGES, "plant.pdf")
    ingest_pdf(path, title_override="Old")
    ingest_pdf(path, title_override="New")
    assert {m["title"] for m in get_collection().get()["metadatas"]} == {"New"}


def test_default_chunks_fit_the_embedding_models_window():
    # MiniLM reads about 256 word pieces; default chunks must stay near 150 words
    from ingest import CHUNK_WORDS
    assert 100 <= CHUNK_WORDS <= 200
    assert all(len(c.split()) <= CHUNK_WORDS for c in chunk_text(" ".join(["w"] * 2000)))


# --- citation formats and placeholder titles --------------------------------
from generator import normalize_citations  # noqa: E402


@pytest.mark.parametrize("raw,expected", [
    ("A\u30102\u3011.", "A[2]."),
    ("A\u30101, 2\u3011 B[3]", "A[1, 2] B[3]"),
    ("A\u30101\u2020source\u3011", "A[1]"),
    ("A\u30101;2\u3011", "A[1, 2]"),
    ("array a[0] and text", "array a[0] and text"),
])
def test_normalize_citations(raw, expected):
    assert normalize_citations(raw) == expected


@pytest.mark.parametrize("raw,ok", [
    ("(anonymous)", False), ("Untitled", False), ("", False), ("Microsoft Word - plan.docx", False),
    ("report.docx", False), ("Aghaaz Ownership Framework", True), ("Annual Report 2026", True),
])
def test_placeholder_pdf_titles_fall_back_to_filename(raw, ok):
    from ingest import _usable_title
    assert _usable_title(raw) is ok
