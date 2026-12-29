# Held-out messy inputs: llm-cost-latency

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill llm-cost-latency --write`.

## Round 1: 6 of 6 pass

Six request-log exports with the slips real logging pipelines produce, priced with the placeholder price table.

First run, before any fix: 3 of 6.

| Case | What is messy about it | Result |
|---|---|---|
| tokens_grouped | Token counts exported with thousands separators (10,000) | pass |
| success_variants | success written as TRUE, Y, 0 and error by different services | pass |
| unknown_model | A model that is not in the price table | pass |
| latency_seconds | Latency logged in seconds under latency_s | pass |
| repeated_header | Two log files concatenated, so the header row appears again mid-file | pass |
| cached_exceeds_input | A broken row reports more cached tokens than input tokens | pass |

Three real gaps. A success value of Y is counted as a failure, because only true, 1 and yes are read as success, so the success rate halves and cost per successful call doubles. Two concatenated logs with a repeated header row stop the run with an unclear error (it names the bad timestamp, not the repeated header). And a broken row with more cached tokens than input tokens is priced below its own uncached twin instead of being flagged, which understates cost. The first two fail loudly or visibly; the third is the one that matters, because it is silent. No script was changed for these files.

Round 1 has since been used to make fixes (more success words read, and any value it cannot place stops the run; cached tokens above input are priced as uncached and reported; repeated header rows are skipped), so it now counts as seen. Round 2 is the honest number.

## Round 2: 5 of 5 pass

Round 2: five new log exports, written before any fix from round 1 was made.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| success_words | success written as Success, OK, FAILED and false | pass |
| cached_over_input | One row reports 5,000 cached tokens of 4,000 input tokens | pass |
| header_case_repeat | Two logs concatenated; the second header is in Title Case | pass |
| latency_grouped | Latency exported as 1,250 with a thousands separator | pass |
| blank_model | One row has no model name, so it cannot be priced | pass |

One check was tightened after the first run of this round: cached_over_input looked for the word cached anywhere in the output, where it could match an ordinary field name. It now looks only at the log warnings.
