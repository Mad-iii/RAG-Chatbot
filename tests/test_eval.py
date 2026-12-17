import json

from eval.run_eval import run


def test_eval_harness_runs_offline_and_reports_mechanics():
    qs = [json.loads(line) for line in open("eval/questions.jsonl", encoding="utf-8") if line.strip()]
    result = run("eval/sample/handbook.pdf", qs, fake_embedder=True)
    s = result["summary"]
    assert s["n_answerable"] == 10 and s["embedder"].startswith("fake")
    assert len(result["rows"]) == len(qs)
    assert all("retrieval_rank" in r for r in result["rows"] if r["answerable"])


def test_eval_harness_scores_generation_with_a_fake_model(fake_llm):
    from generator import NOT_COVERED
    fake_llm(lambda user: NOT_COVERED if "founded" in user else "Answer 21 days [1].")
    qs = [{"q": "How long is the standard loan period?", "answerable": True, "page": 1, "expect": ["21 days"]},
          {"q": "Who founded the library?", "answerable": False}]
    g = run("eval/sample/handbook.pdf", qs, llm=True, fake_embedder=True)["summary"]["generation"]
    assert g == {"answerable": 1, "contains_expected": 1, "grounded": 1, "unanswerable": 1, "refused_correctly": 1}
