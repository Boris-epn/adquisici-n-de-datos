# M8: evaluacion de recuperacion
import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean


def precision_at_5(ranking, judgments):
    # Denominador fijo 5, incluso con menos resultados.
    return sum(judgments.get(doc, 0) >= 1 for doc in ranking[:5]) / 5


def ndcg_at_10(ranking, judgments):
    def dcg(grades):
        return sum((2 ** grade - 1) / math.log2(i + 1)
                   for i, grade in enumerate(grades[:10], start=1))
    actual = dcg([judgments.get(doc, 0) for doc in ranking[:10]])
    ideal = dcg(sorted(judgments.values(), reverse=True))
    return actual / ideal if ideal else 0.0


def read_csv(path, required):
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"{path}: cabecera ausente o duplicada")
        missing = set(required) - set(reader.fieldnames)
        if missing:
            raise ValueError(f"{path}: faltan columnas {sorted(missing)}")
        rows = list(reader)
    if any(None in row for row in rows):
        raise ValueError(f"{path}: columnas adicionales")
    return rows


def value(row, field):
    result = (row.get(field) or "").strip()
    if not result:
        raise ValueError(f"Campo vacio: {field}")
    return result


def load_queries(path):
    queries = {}
    for row in read_csv(path, ("query_id", "query", "intent")):
        qid = value(row, "query_id")
        if qid in queries:
            raise ValueError(f"query_id duplicado: {qid}")
        queries[qid] = (value(row, "query"), value(row, "intent"))
    if len(queries) < 5:
        raise ValueError("Se requieren al menos cinco consultas")
    return queries


def load_sample(path):
    ids = [value(row, "doc_id") for row in read_csv(path, ("doc_id",))]
    if len(ids) != 50 or len(set(ids)) != 50:
        raise ValueError("La muestra debe contener 50 doc_id distintos")
    return set(ids)


def load_qrels(path, query_ids, sample_ids):
    judgments = {qid: {} for qid in query_ids}
    for row in read_csv(path, ("query_id", "doc_id", "relevance")):
        qid, doc = value(row, "query_id"), value(row, "doc_id")
        grade = value(row, "relevance")
        if qid not in judgments or doc not in sample_ids:
            raise ValueError(f"Qrel fuera de consultas o muestra: {qid}, {doc}")
        if grade not in {"0", "1", "2"} or doc in judgments[qid]:
            raise ValueError(f"Qrel duplicado o grado invalido: {qid}, {doc}")
        judgments[qid][doc] = int(grade)
    for qid, docs in judgments.items():
        if set(docs) != sample_ids:
            raise ValueError(f"Qrels incompletos para {qid}: {len(docs)}/50")
    return judgments


def load_rankings(path, query_ids):
    groups = defaultdict(list)
    columns = ("query_id", "doc_id", "rank", "score", "corpus", "model")
    for row in read_csv(path, columns):
        qid = value(row, "query_id")
        if qid not in query_ids:
            raise ValueError(f"Consulta desconocida: {qid}")
        corpus, model = value(row, "corpus"), value(row, "model")
        key = (corpus, model, qid)
        if all(not (row.get(name) or "").strip() for name in ("doc_id", "rank", "score")):
            if key in groups:
                raise ValueError(f"Ranking vacío duplicado o mezclado: {key}")
            groups[key] = []
            continue
        if key in groups and not groups[key]:
            raise ValueError(f"Ranking vacío mezclado con documentos: {key}")
        doc = value(row, "doc_id")
        rank = int(value(row, "rank"))
        score = float(value(row, "score"))
        if rank < 1 or not math.isfinite(score):
            raise ValueError("Rank o score invalido")
        groups[(corpus, model, qid)].append((rank, doc))
    if not groups:
        raise ValueError("No hay rankings")
    result = {}
    for key, entries in groups.items():
        entries.sort()
        ranks = [rank for rank, doc in entries]
        docs = [doc for rank, doc in entries]
        if ranks != list(range(1, len(ranks) + 1)) or len(set(docs)) != len(docs):
            raise ValueError(f"Ranks no consecutivos o documentos repetidos: {key}")
        result[key] = docs
    return result


def evaluate(queries, judgments, rankings):
    systems = sorted({(corpus, model) for corpus, model, qid in rankings})
    rows = []
    for corpus, model in systems:
        per_query = []
        for qid in sorted(queries):
            key = (corpus, model, qid)
            if key not in rankings:
                raise ValueError(f"Falta ranking para {key}")
            ranking = rankings[key]
            p5 = precision_at_5(ranking, judgments[qid])
            n10 = ndcg_at_10(ranking, judgments[qid])
            per_query.append((p5, n10))
            rows.append({"corpus": corpus, "model": model, "scope": "query", "query_id": qid, "precision_at_5": p5, "ndcg_at_10": n10})
        rows.append({"corpus": corpus, "model": model, "scope": "macro", "query_id": "", "precision_at_5": mean(x[0] for x in per_query), "ndcg_at_10": mean(x[1] for x in per_query)})
    return rows

def main():
    parser = argparse.ArgumentParser(description="Evaluacion M8 con juicios y rankings CSV")
    for name in ("queries", "sample", "qrels", "rankings", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    inputs = (args.queries, args.sample, args.qrels, args.rankings)
    if args.output.resolve() in {path.resolve() for path in inputs}:
        parser.error("La salida no puede sobrescribir una entrada")
    try:
        queries = load_queries(args.queries)
        sample = load_sample(args.sample)
        judgments = load_qrels(args.qrels, queries, sample)
        rankings = load_rankings(args.rankings, queries)
        rows = evaluate(queries, judgments, rankings)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=("corpus", "model", "scope", "query_id", "precision_at_5", "ndcg_at_10"))
            writer.writeheader()
            writer.writerows(rows)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(f"Resultados escritos en {args.output}")


if __name__ == "__main__":
    main()
