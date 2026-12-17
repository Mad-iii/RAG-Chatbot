"""Small evaluation harness for Scholar.

    python eval/run_eval.py                          # retrieval only, real embedding model
    GROQ_API_KEY=... python eval/run_eval.py --llm   # also generation: answers, citations, refusals

Options: --pdf PATH --questions PATH --top-k N --out PATH --fake-embedder (offline mechanics check only).

Retrieval is scored by the rank of the first retrieved chunk from the expected page (1 = best).
Generation is scored on: answer contains an expected string, answer carries valid citations, and
unanswerable questions get the "not covered" reply. The bundled sample is 3 short pages, so treat
it as a smoke test; point --pdf and --questions at your own documents for a meaningful number.
"""
import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(pdf, questions, top_k=5, llm=False, fake_embedder=False, chroma_path=None):
    os.environ["CHROMA_PATH"] = chroma_path or tempfile.mkdtemp()
    import db
    db.reset()
    import embedder
    if fake_embedder:
        from eval.fake_embedder import FakeEmbedder
        embedder._model = FakeEmbedder()

    from ingest import ingest_pdf
    from retriever import retrieve
    ingest_pdf(pdf)

    rows, ranks = [], []
    gen = {"answerable": 0, "contains_expected": 0, "grounded": 0, "unanswerable": 0, "refused_correctly": 0}
    for item in questions:
        chunks = retrieve(item["q"], top_k=top_k)
        row = {"q": item["q"], "answerable": item["answerable"]}
        if item["answerable"]:
            rank = next((i for i, (_, m) in enumerate(chunks, 1) if m["page"] == item["page"]), None)
            row["retrieval_rank"] = rank
            ranks.append(rank)
        if llm:
            from generator import generate_answer
            res = generate_answer(item["q"], chunks)
            row.update(status=res["status"], answer=res["answer"])
            if item["answerable"]:
                gen["answerable"] += 1
                gen["contains_expected"] += all(e.lower() in res["answer"].lower() for e in item["expect"])
                gen["grounded"] += res["status"] == "grounded"
            else:
                gen["unanswerable"] += 1
                gen["refused_correctly"] += res["status"] == "not_covered"
        rows.append(row)

    found = [r for r in ranks if r]
    summary = {
        "n_answerable": len(ranks),
        "retrieval_hit_at_k": f"{len(found)}/{len(ranks)}",
        "retrieval_top1": f"{sum(r == 1 for r in found)}/{len(ranks)}",
        "retrieval_mrr": round(sum(1 / r for r in found) / len(ranks), 3) if ranks else None,
        "top_k": top_k,
        "embedder": "fake (offline check only)" if fake_embedder else "all-MiniLM-L6-v2",
    }
    if llm:
        summary["generation"] = gen
    return {"summary": summary, "rows": rows}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", default="eval/sample/handbook.pdf")
    ap.add_argument("--questions", default="eval/questions.jsonl")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--fake-embedder", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    with open(a.questions, encoding="utf-8") as f:
        questions = [json.loads(line) for line in f if line.strip()]
    result = run(a.pdf, questions, a.top_k, a.llm, a.fake_embedder)
    print(json.dumps(result["summary"], indent=2))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
    return result


if __name__ == "__main__":
    main()
