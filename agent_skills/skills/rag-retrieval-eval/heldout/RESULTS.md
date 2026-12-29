# Held-out messy inputs: rag-retrieval-eval

**5 of 6 passed.** Six small label and run files with the mismatches that show up when relevance labels and retriever logs come from different systems.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill rag-retrieval-eval --write`.

| Case | What is messy about it | Result |
|---|---|---|
| id_case_and_spaces | Labels use kb-001, the retriever logs ' KB-001#1 ' with spaces | fail: `runs.case_run.overall.hit@5 eq 1.0` got `0.0`; `runs.case_run.overall.mrr eq 1.0` got `0.0` |
| rows_out_of_rank_order | Run rows are not sorted by rank; the relevant chunk is at rank 3 | pass |
| repeat_chunks | Three chunks of the same relevant document fill the top of the list | pass |
| unjudged_query | The run has a query with no relevance labels | pass |
| zero_relevance_rows | Labels include relevance 0 rows (judged not relevant) | pass |
| trec_headers | Labels exported with TREC column names (qid, docno, rel) | pass |

## What the failures mean

One gap. Labels written as kb-001 do not match retriever ids KB-001#1, so a relevant chunk scores as a miss and every metric reads 0. Document ids can be case sensitive in some systems, so this is a judgement call, but at minimum the script should warn when no labelled document id appears in the run at all. No script was changed for these files.
