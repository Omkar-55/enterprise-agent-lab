#!/usr/bin/env python3
"""Score a RAG retriever against relevance labels, and compare two retriever runs.

Per run: hit rate, recall, precision, MRR and nDCG at k (graded relevance),
the share of top-k slots taken by repeat chunks of a document already shown,
queries with no relevant result in the top k (the generator cannot fix these),
and queries with no labels (they cannot be scored). With --compare, a second
run is scored the same way and the two are compared per query on nDCG@k:
wins, losses, ties, a two-sided sign test and a paired bootstrap interval.

Usage:
  retrieval_eval.py qrels.csv run.csv [--compare run2.csv] [--queries queries.csv]
                    [--k 5] [--chunk-sep '#'] [--format json|md]

qrels.csv: query_id, doc_id, relevance (0 = not relevant, 1-3 = more relevant)
run.csv:   query_id, rank, chunk_id (or doc_id), [score]
queries.csv (optional): query_id, query, category
Chunk ids like KB-012#3 are mapped to their document with --chunk-sep.
"""
import argparse
import csv
import json
import math
import random
import re
import sys
from pathlib import Path


class InputError(Exception):
    pass


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in next(r, [])]
        return [dict(zip(header, [c.strip() for c in row])) for row in r if any(c.strip() for c in row)], header


LABEL_WARNINGS = []


def load_qrels(path):
    rows, header = read(path)
    for col in ("query_id", "doc_id", "relevance"):
        if col not in header:
            raise InputError(f"{path}: missing column {col}")
    out, grades = {}, {}
    for n, r in enumerate(rows, start=2):
        try:
            g = int(float(r["relevance"]))
        except ValueError:
            raise InputError(f"{Path(path).name} row {n}: relevance {r['relevance']!r} is not a number; "
                             "use graded numbers (0 not relevant, 1, 2, 3 most relevant)") from None
        grades.setdefault((r["query_id"], r["doc_id"]), []).append(g)
    for (q, d), gs in grades.items():
        out.setdefault(q, {})[d] = max(gs)
        if len(set(gs)) > 1:
            LABEL_WARNINGS.append(f"conflicting labels for {q} / {d}: {', '.join(map(str, gs))}; scored with the highest, "
                                  f"{max(gs)}. Settle the label, because the metrics move with it")
    return out


def load_run(path, sep):
    rows, header = read(path)
    idcol = "chunk_id" if "chunk_id" in header else "doc_id" if "doc_id" in header else None
    if not idcol or "query_id" not in header or "rank" not in header:
        raise InputError(f"{path}: needs query_id, rank and chunk_id or doc_id")
    out = {}
    for r in rows:
        doc = r[idcol].split(sep)[0] if sep else r[idcol]
        out.setdefault(r["query_id"], []).append((int(float(r["rank"])), doc, r[idcol]))
    return {q: [(d, c) for _, d, c in sorted(v)] for q, v in out.items()}


def align_ids(qrels, run, sep):
    """Match run document ids to labelled ids that differ only in case, and say so.
    Warn when no run document appears in the labels at all, since every metric then reads 0."""
    labelled = {d for rels in qrels.values() for d in rels}
    by_fold = {}
    for d in labelled:
        by_fold.setdefault(d.casefold(), set()).add(d)
    warnings, folded = [], []
    out = {}
    for q, items in run.items():
        new = []
        for d, c in items:
            if d not in labelled and len(by_fold.get(d.casefold(), ())) == 1:
                (to,) = by_fold[d.casefold()]
                folded.append((d, to))
                d = to
            new.append((d, c))
        out[q] = new
    if folded:
        a, b = folded[0]
        warnings.append(f"matched {len(folded)} run id(s) to labels by ignoring case (e.g. {a} -> {b}); "
                        "check that ids are not case sensitive in your system")
    judged = [q for q in out if q in qrels]
    if judged and not any(d in labelled for q in judged for d, _ in out[q]):
        warnings.append("none of the run's document ids appear in the labels, so every metric reads 0; "
                        f"check the id format and --chunk-sep (now {sep!r})")
    return out, warnings


def dcg(gains):
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def score_query(ranked, rels, k):
    top, seen, docs = ranked[:k], set(), []
    repeats = 0
    for d, _ in top:
        if d in seen:
            repeats += 1
        else:
            seen.add(d)
            docs.append(d)
    relevant = {d for d, g in rels.items() if g > 0}
    # Credit each document once: repeat chunks add no new information.
    gains = [rels.get(d, 0) for d in docs]
    ideal = sorted((g for g in rels.values() if g > 0), reverse=True)[:k]
    first = next((i for i, d in enumerate(docs, 1) if d in relevant), None)
    found = len(relevant & set(docs))
    return {
        "hit": 1.0 if found else 0.0,
        "recall": found / len(relevant) if relevant else 0.0,
        "precision": found / k,
        "mrr": 1 / first if first else 0.0,
        "ndcg": dcg(gains) / dcg(ideal) if ideal else 0.0,
        "repeat_share": repeats / k,
        "first_relevant_rank": first,
    }


def evaluate(qrels, run, k, queries=None):
    queries = queries or {}
    per, unjudged, missing_runs = {}, [], []
    for q in sorted(set(run) | set(qrels)):
        if q not in qrels or not any(g > 0 for g in qrels[q].values()):
            if q in run:
                unjudged.append(q)
            continue
        if q not in run:
            missing_runs.append(q)
            per[q] = score_query([], qrels[q], k)
            continue
        per[q] = score_query(run[q], qrels[q], k)
    def mean(key, qs):
        return round(sum(per[q][key] for q in qs) / len(qs), 4) if qs else None
    keys = ["hit", "recall", "precision", "mrr", "ndcg", "repeat_share"]
    overall = {f"{m}@{k}" if m not in ("mrr", "repeat_share") else m: mean(m, list(per)) for m in keys}
    by_cat = {}
    for q in per:
        by_cat.setdefault(queries.get(q, {}).get("category") or "all", []).append(q)
    categories = {c: {"queries": len(qs), f"ndcg@{k}": mean("ndcg", qs), f"recall@{k}": mean("recall", qs)}
                  for c, qs in sorted(by_cat.items())} if queries else {}
    misses = [{"query_id": q, "query": queries.get(q, {}).get("query", ""),
               "category": queries.get(q, {}).get("category", "")} for q in per if per[q]["hit"] == 0]
    return {"queries_scored": len(per), "overall": overall, "by_category": categories,
            "misses_at_k": misses, "unjudged_queries": unjudged, "queries_missing_from_run": missing_runs,
            "_per_query": per}


def sign_test(wins, losses):
    n = wins + losses
    if n == 0:
        return 1.0
    x = min(wins, losses)
    p = sum(math.comb(n, i) for i in range(x + 1)) / 2 ** n
    return min(1.0, 2 * p)


def compare(a, b, k, queries, iters=2000, seed=7):
    qs = sorted(set(a["_per_query"]) & set(b["_per_query"]))
    deltas = [(q, b["_per_query"][q]["ndcg"] - a["_per_query"][q]["ndcg"]) for q in qs]
    wins = [q for q, d in deltas if d > 1e-9]
    losses = [q for q, d in deltas if d < -1e-9]
    rng = random.Random(seed)
    vals = [d for _, d in deltas]
    boots = sorted(sum(rng.choice(vals) for _ in vals) / len(vals) for _ in range(iters)) if vals else []
    ci = [round(boots[int(0.025 * iters)], 4), round(boots[int(0.975 * iters) - 1], 4)] if boots else None
    cat_delta = {}
    for c in (a["by_category"] or {}):
        if c in b["by_category"]:
            cat_delta[c] = round(b["by_category"][c][f"ndcg@{k}"] - a["by_category"][c][f"ndcg@{k}"], 4)
    biggest = sorted(deltas, key=lambda x: x[1])
    def label(q, d):
        return {"query_id": q, "query": queries.get(q, {}).get("query", ""), "ndcg_delta": round(d, 4)}
    notes = []
    if ci and ci[0] <= 0 <= ci[1]:
        notes.append(f"The 95% interval includes 0, so neither run is better overall on ndcg@{k}; decide by query type.")
    elif ci:
        notes.append(f"The second run is {'better' if ci[0] > 0 else 'worse'} overall: the 95% interval excludes 0.")
    ups = [c for c, v in cat_delta.items() if v >= 0.2]
    downs = [c for c, v in cat_delta.items() if v <= -0.2]
    if ups and downs:
        notes.append(f"Mixed result: {', '.join(ups)} improved while {', '.join(downs)} regressed by 0.2 or more. "
                     "If the regressed questions hinge on exact terms (amounts, codes, names), keeping a keyword path "
                     "in hybrid search, or raising its weight, usually recovers them.")
    return {
        "metric": f"ndcg@{k}", "queries": len(qs), "notes": notes,
        "mean_delta": round(sum(vals) / len(vals), 4) if vals else None, "bootstrap_95ci": ci,
        "wins": len(wins), "losses": len(losses), "ties": len(qs) - len(wins) - len(losses),
        "sign_test_p": round(sign_test(len(wins), len(losses)), 4),
        "delta_by_category": cat_delta,
        "worst_regressions": [label(q, d) for q, d in biggest[:3] if d < 0],
        "biggest_gains": [label(q, d) for q, d in reversed(biggest[-3:]) if d > 0],
    }


def strip(res):
    return {k: v for k, v in res.items() if not k.startswith("_")}


def to_md(out, k):
    L = []
    for name, r in out["runs"].items():
        o = r["overall"]
        L += [f"## {name}", "", f"{r['queries_scored']} queries scored. hit@{k} {o[f'hit@{k}']}, recall@{k} {o[f'recall@{k}']}, "
              f"MRR {o['mrr']}, nDCG@{k} {o[f'ndcg@{k}']}, repeat chunks {o['repeat_share']}.", ""]
        if r["by_category"]:
            L += ["| Category | Queries | nDCG | Recall |", "|---|---|---|---|"]
            L += [f"| {c} | {v['queries']} | {v[f'ndcg@{k}']} | {v[f'recall@{k}']} |" for c, v in r["by_category"].items()]
        if r["misses_at_k"]:
            L += ["", f"No relevant result in top {k}: " + "; ".join(f"{m['query_id']} {m['query']}" for m in r["misses_at_k"])]
        if r["unjudged_queries"]:
            L += ["", "Unlabelled, not scored: " + ", ".join(r["unjudged_queries"])]
        for w in r.get("warnings", []):
            L += ["", f"**Check the ids:** {w}"]
        L.append("")
    if "comparison" in out:
        c = out["comparison"]
        L += ["## Comparison (second run minus first)", "",
              f"{c['metric']} mean change {c['mean_delta']} (95% CI {c['bootstrap_95ci']}); "
              f"{c['wins']} wins, {c['losses']} losses, {c['ties']} ties; sign test p = {c['sign_test_p']}.",
              "By category: " + ", ".join(f"{k_} {v:+}" for k_, v in c["delta_by_category"].items()), ""]
        L += [f"- {n}" for n in c["notes"]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("qrels")
    ap.add_argument("run")
    ap.add_argument("--compare")
    ap.add_argument("--queries")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--chunk-sep", default="#", help="separator between document id and chunk number ('' for none)")
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        qrels = load_qrels(a.qrels)
        queries = {r["query_id"]: r for r in read(a.queries)[0]} if a.queries else {}
        run_a, warn_a = align_ids(qrels, load_run(a.run, a.chunk_sep), a.chunk_sep)
        warn_a = LABEL_WARNINGS + warn_a
        ra = evaluate(qrels, run_a, a.k, queries)
        if warn_a:
            ra["warnings"] = warn_a
        out = {"k": a.k, "runs": {Path(a.run).stem: ra}}
        if a.compare:
            run_b, warn_b = align_ids(qrels, load_run(a.compare, a.chunk_sep), a.chunk_sep)
            warn_b = LABEL_WARNINGS + warn_b
            rb = evaluate(qrels, run_b, a.k, queries)
            if warn_b:
                rb["warnings"] = warn_b
            out["runs"][Path(a.compare).stem] = rb
            out["comparison"] = compare(ra, rb, a.k, queries)
    except (InputError, OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out["runs"] = {n: strip(r) for n, r in out["runs"].items()}
    print(json.dumps(out, indent=2) if a.format == "json" else to_md(out, a.k))
    return 0


if __name__ == "__main__":
    sys.exit(main())
