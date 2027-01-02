import csv
import math
import subprocess
import sys

import pytest

from src.evaluation import evaluate, load_qrels, load_rankings, ndcg_at_10, precision_at_5


def test_metrics():
    judgments = {"a": 2, "b": 1, "c": 0}
    assert precision_at_5(["b", "a", "c"], judgments) == pytest.approx(0.4)
    expected = (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
    assert ndcg_at_10(["b", "a"], judgments) == pytest.approx(expected)
    assert ndcg_at_10(["c"], {"c": 0}) == 0


def test_missing_ranking_errors_and_unjudged_is_zero():
    queries = {"q1": None, "q2": None}
    judgments = {"q1": {"a": 1}, "q2": {"a": 1}}
    with pytest.raises(ValueError, match="Falta ranking"):
        evaluate(queries, judgments, {("c", "m", "q1"): ["a"]})
    rows = evaluate({"q1": None}, judgments, {("c", "m", "q1"): ["other", "a"]})
    assert rows[0]["precision_at_5"] == pytest.approx(0.2)
    assert rows[0]["ndcg_at_10"] == pytest.approx(1 / math.log2(3))

def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def test_cli_with_synthetic_data(tmp_path):
    queries, sample, qrels, rankings, output = [tmp_path / name for name in ("queries.csv", "sample.csv", "qrels.csv", "rankings.csv", "out.csv")]
    ids = [f"q{i}" for i in range(5)]
    docs = [f"d{i}" for i in range(50)]
    write_csv(queries, ("query_id", "query", "intent"), [(q, "test query", "test intent") for q in ids])
    write_csv(sample, ("doc_id",), [(d,) for d in docs])
    write_csv(qrels, ("query_id", "doc_id", "relevance"), [(q, d, 2 if d == "d0" else 1 if d == "d1" else 0) for q in ids for d in docs])
    write_csv(rankings, ("query_id", "doc_id", "rank", "score", "corpus", "model"), [(q, d, rank, 3 - rank, "c", "m") for q in ids for rank, d in enumerate(docs[:2], 1)])
    args = [sys.executable, "src/evaluation.py"]
    for name, path in (("queries", queries), ("sample", sample), ("qrels", qrels), ("rankings", rankings), ("output", output)):
        args.extend(["--" + name, str(path)])
    result = subprocess.run(args, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 6
    assert rows[-1]["scope"] == "macro"
    assert float(rows[-1]["precision_at_5"]) == pytest.approx(0.4)
    assert float(rows[-1]["ndcg_at_10"]) == pytest.approx(1.0)
    write_csv(qrels, ("query_id", "doc_id", "relevance"), [("q0", "d0", 2)])
    with pytest.raises(ValueError, match="incompletos"):
        load_qrels(qrels, ids, set(docs))
    write_csv(rankings, ("query_id", "doc_id", "rank", "score", "corpus", "model"), [("q0", "d0", 2, 1, "c", "m")])
    with pytest.raises(ValueError, match="Ranks"):
        load_rankings(rankings, ids)

def test_explicit_empty_ranking_and_macro(tmp_path):
    path = tmp_path / "rankings.csv"
    header = ("query_id", "doc_id", "rank", "score", "corpus", "model")
    empty = ("q1", "", "", "", "c", "m")
    normal = ("q1", "a", 1, 1, "c", "m")
    write_csv(path, header, [empty, ("q2", "a", 1, 1, "c", "m")])
    rankings = load_rankings(path, {"q1", "q2"})
    assert rankings[("c", "m", "q1")] == []
    rows = evaluate({"q1": None, "q2": None}, {"q1": {"a": 1}, "q2": {"a": 2}}, rankings)
    assert rows[0]["precision_at_5"] == 0
    assert rows[0]["ndcg_at_10"] == 0
    assert rows[-1]["precision_at_5"] == pytest.approx(0.1)
    assert rows[-1]["ndcg_at_10"] == pytest.approx(0.5)
    for entries in ([empty, normal], [normal, empty], [empty, empty]):
        write_csv(path, header, entries)
        with pytest.raises(ValueError):
            load_rankings(path, {"q1", "q2"})
