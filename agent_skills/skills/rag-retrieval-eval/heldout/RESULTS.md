# Held-out messy inputs: rag-retrieval-eval

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill rag-retrieval-eval --write`.

## Round 1: 5 of 6 pass

Six small label and run files with the mismatches that show up when relevance labels and retriever logs come from different systems.

First run, before any fix: 5 of 6.

| Case | What is messy about it | Result |
|---|---|---|
| id_case_and_spaces | Labels use kb-001, the retriever logs ' KB-001#1 ' with spaces | fail: `runs.case_run.overall.hit@5 eq 1.0` got `0.0`; `runs.case_run.overall.mrr eq 1.0` got `0.0` |
| rows_out_of_rank_order | Run rows are not sorted by rank; the relevant chunk is at rank 3 | pass |
| repeat_chunks | Three chunks of the same relevant document fill the top of the list | pass |
| unjudged_query | The run has a query with no relevance labels | pass |
| zero_relevance_rows | Labels include relevance 0 rows (judged not relevant) | pass |
| trec_headers | Labels exported with TREC column names (qid, docno, rel) | pass |

One gap. Labels written as kb-001 do not match retriever ids KB-001#1, so a relevant chunk scores as a miss and every metric reads 0. Document ids can be case sensitive in some systems, so this is a judgement call, but at minimum the script should warn when no labelled document id appears in the run at all. No script was changed for these files.

## Round 2: 2 of 4 pass

Round 2: four new label and run pairs, written before any fix from round 1 was made.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| id_case | Labels say DOC_12, the retriever logs doc_12#p3 | fail: `runs.case_run.overall.hit@5 eq 1.0` got `0.0` |
| other_chunk_separator | Chunk ids use :: instead of #, so no run id matches a label as given | fail: `$stdout contains "none of the"` got `"{\n  \"k\": 5,\n  \"runs\": {\n    \"sep_run\": {\n      \"queries_scored\": 1,\n      \"overall\": {\n        \"hit@5\": 0.0,\n        \"recall@5\": 0.0,\n        \"precision@5\": 0.0..."` |
| conflicting_labels | The same query and document labelled twice, relevance 1 and 3 | pass |
| query_id_spaces | Query ids padded with spaces on both sides | pass |
