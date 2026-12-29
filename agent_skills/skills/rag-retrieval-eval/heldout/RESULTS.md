# Held-out messy inputs: rag-retrieval-eval

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill rag-retrieval-eval --write`.

## Round 1: 6 of 6 pass

Six small label and run files with the mismatches that show up when relevance labels and retriever logs come from different systems.

First run, before any fix: 5 of 6.

| Case | What is messy about it | Result |
|---|---|---|
| id_case_and_spaces | Labels use kb-001, the retriever logs ' KB-001#1 ' with spaces | pass |
| rows_out_of_rank_order | Run rows are not sorted by rank; the relevant chunk is at rank 3 | pass |
| repeat_chunks | Three chunks of the same relevant document fill the top of the list | pass |
| unjudged_query | The run has a query with no relevance labels | pass |
| zero_relevance_rows | Labels include relevance 0 rows (judged not relevant) | pass |
| trec_headers | Labels exported with TREC column names (qid, docno, rel) | pass |

One gap. Labels written as kb-001 do not match retriever ids KB-001#1, so a relevant chunk scores as a miss and every metric reads 0. Document ids can be case sensitive in some systems, so this is a judgement call, but at minimum the script should warn when no labelled document id appears in the run at all. No script was changed for these files.

Round 1 has since been used to make a fix (ids that differ only in case are matched and reported, and the script warns when no run id appears in the labels), so it now counts as seen. Round 2 is the honest number.

## Round 2: 4 of 4 pass

Round 2: four new label and run pairs, written before any fix from round 1 was made.

First run, before any fix: 2 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| id_case | Labels say DOC_12, the retriever logs doc_12#p3 | pass |
| other_chunk_separator | Chunk ids use :: instead of #, so no run id matches a label as given | pass |
| conflicting_labels | The same query and document labelled twice, relevance 1 and 3 | pass |
| query_id_spaces | Query ids padded with spaces on both sides | pass |

Two checks were corrected after the first run of this round because they were wrong, not the script: id_case and conflicting_labels looked for the words case and conflict anywhere in the output, and the run names (case_run, conflict_run) contain those words. Both now look only at the run's warnings.

One miss on new files: the same query and document labelled twice with different relevance (1 and 3) is not reported; the script keeps one of the two without saying which, so nDCG can move by chance. That is the next fix.

Round 2 has since been used to make a fix, so it now counts as seen. Round 3 is the honest number.

## Round 3: 5 of 5 pass

Round 3: five new label and run pairs, written and pushed before the round 2 fix was made.

First run, before any fix: 3 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| conflicting_grades | One document labelled 0 and 2 for the same query | pass |
| same_label_twice | The same label row repeated, with the same grade | pass |
| text_grades | Relevance written as high and low instead of numbers | pass |
| custom_separator | Chunk ids like POL-9_chunk_4, with --chunk-sep _chunk_ | pass |
| space_and_case | Label kb-7 with a trailing space, run id KB-7#2 | pass |

5 of 5 after the fix that followed round 2 (3 of 5 before it). Conflicting labels for the same query and document are now reported and scored with the higher grade, and a grade written as text stops the run with a one-line error.
