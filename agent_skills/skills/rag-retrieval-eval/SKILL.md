---
name: rag-retrieval-eval
description: Measures the retrieval step of a RAG system or enterprise search against relevance labels - hit rate, recall, precision, MRR and nDCG at k with graded relevance, repeat chunks of one document crowding the top k, queries where nothing relevant was retrieved, and unlabelled queries - and compares two retriever runs (chunking, embeddings, hybrid search, reranker) per query with wins, losses, a sign test, a bootstrap interval and a split by query type. Use when a user shares retrieval results, search logs with relevance labels, or two retriever configurations and asks whether retrieval is good enough, which retriever is better, why the assistant misses answers, or whether a reranker or new embeddings helped. For scoring the final generated answers, use eval-case-writer.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: ai-product
---

# RAG retrieval eval

When a RAG assistant gives a wrong answer, the first question is whether the
right document was retrieved at all. This skill answers it with standard
retrieval metrics, and it shows when a retriever change that "didn't move the
average" helped one kind of question and broke another.

## Inputs

- `qrels.csv`: query_id, doc_id, relevance (0 to 3).
- One or two runs: query_id, rank, chunk_id (or doc_id), score. Chunk ids
  such as `KB-012#3` map to their document with `--chunk-sep '#'`.
- Optional `queries.csv`: query_id, query, category, for the split by query
  type.

## Steps

1. Run:
   ```bash
   python3 scripts/retrieval_eval.py qrels.csv run_a.csv --compare run_b.csv \
     --queries queries.csv --k 5 --format md
   ```
   Use the k that the generator really receives.
2. Read [references/retrieval_metrics.md](references/retrieval_metrics.md).
3. Deliver:
   - a verdict per run on whether retrieval is good enough, using hit@k and
     nDCG@k;
   - the comparison, with its interval and the split by query type;
   - the missed queries by type, with the likely fix for each;
   - unlabelled queries to label.

## Rules

- When the bootstrap interval includes 0, do not call a winner on the
  average. Say what changed by query type instead.
- With fewer than about 20 queries per type, call the result directional.
- A missed retrieval is a retrieval problem. Do not suggest prompt changes for
  it.

## Example

`examples/` holds a synthetic HR and IT help-desk knowledge base: 20 questions
and two runs, keyword (BM25) and hybrid with a reranker.

- **Averages:** nDCG@5 is about 0.59 for both runs, with 7 wins, 6 losses and
  a sign test p of 1.0.
- **How-to questions:** the hybrid run helps them a lot (+0.67).
- **Numeric questions:** the hybrid run misses all five, such as hotel limits,
  cab caps and sick days. Keyword search found them.
- **Fix:** hybrid weighting that keeps the keyword path.
