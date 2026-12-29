# Retrieval metrics, and what to do about them

| Metric | Question it answers |
|---|---|
| hit@k | Did any relevant document make the top k? A miss here cannot be fixed by the prompt or the model. |
| recall@k | What share of the relevant documents made the top k? Matters when answers need several sources. |
| precision@k | What share of the top k is relevant? Low precision fills the context with noise. |
| MRR | How high is the first relevant result? |
| nDCG@k | Are the most relevant documents near the top? Uses graded labels. The best single number for comparing two retrievers. |
| repeat share | How many top-k slots are taken by more chunks of a document already shown. They waste context. |

## Comparing two retrievers

- Compare on the same labelled queries. Use per-query wins and losses with
  the sign test, plus the bootstrap interval of the mean change. If the
  interval includes 0, the average has not moved.
- **Always split by query type.** An unchanged average often hides a big gain
  on one type and a big loss on another. A classic case: dense or semantic
  retrieval helps how-to questions but drops exact terms such as amounts, codes
  and product names, which keyword search finds.
- A change that fixes misses (hit@k) is worth more than one that reorders
  results that were already found.

## Usual fixes

| Symptom | Things to try |
|---|---|
| Misses on exact terms, numbers, codes | Hybrid search (keyword plus vector) with tuned weights; keep a keyword path for ids |
| Relevant documents found but ranked low | A reranker; better chunk titles |
| Repeat chunks crowd the top k | Collapse by document, or a diversity step (MMR) |
| Misses on long procedures | Larger or overlapping chunks; index section headings |

## Labels

- Label at document level unless answers depend on a specific chunk.
- 20 to 50 real user questions per query type is enough to see differences
  this large; use more to detect a few points of change.
- Queries with no labels are not scored. Label them rather than read them as
  failures.
