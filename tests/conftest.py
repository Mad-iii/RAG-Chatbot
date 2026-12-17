import io
import sys
from pathlib import Path

import pytest
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.fake_embedder import FakeEmbedder  # noqa: E402


def make_pdf(pages):
    """Return PDF bytes with one page per list of lines."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setTitle("")   # reportlab otherwise writes the title "untitled"
    for lines in pages:
        y = 780
        for line in lines:
            c.drawString(50, y, line)
            y -= 20
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Fresh vector store, fake embedder, and the repo root as working directory for every test."""
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    import db, embedder, generator
    db.reset()
    monkeypatch.setattr(embedder, "_model", FakeEmbedder())
    monkeypatch.setattr(generator, "_client", None)
    yield
    db.reset()


class FakeGroq:
    """Stands in for the Groq client; `reply` is a string or a function of the user message."""
    def __init__(self, reply):
        self.reply, self.calls = reply, []
        self.chat = self
        self.completions = self

    def create(self, model, messages, temperature):
        self.calls.append(messages)
        text = self.reply(messages[-1]["content"]) if callable(self.reply) else self.reply
        msg = type("M", (), {"content": text})()
        return type("R", (), {"choices": [type("C", (), {"message": msg})()]})()


@pytest.fixture()
def fake_llm(monkeypatch):
    import generator

    def install(reply):
        client = FakeGroq(reply)
        monkeypatch.setattr(generator, "_get_client", lambda: client)
        return client
    return install


@pytest.fixture()
def pdf_file(tmp_path):
    def write(pages, name="doc.pdf"):
        p = tmp_path / name
        p.write_bytes(make_pdf(pages))
        return str(p)
    return write
