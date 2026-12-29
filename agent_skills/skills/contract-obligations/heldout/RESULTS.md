# Held-out messy inputs: contract-obligations

**6 of 8 passed.** Eight extractions of two new synthetic contracts, with the mistakes and format slips a model makes when it extracts terms.

The expected results were written before the script was run on these files, and the script was not
changed afterwards to pass them. Regenerate with `python3 harness/heldout_eval.py --skill contract-obligations --write`.

| Case | What is messy about it | Result |
|---|---|---|
| leap_year | Term ends on 29 February; the quote spans a line break | pass |
| paraphrased_quote | The notice quote is a paraphrase, not the contract's words | pass |
| value_disagrees_with_quote | The quote is real but says 30 days while the field says 60 | fail: `issues contains "non_renewal_notice_days"` got `[]` |
| non_iso_date | end_date written as 29/02/2028 | pass |
| string_boolean | auto_renew given as the string "yes" | fail: `issues contains "auto_renew"` got `[]` |
| missing_file | The extraction points at a contract file that is not there | pass |
| string_amount | Fee amount as the string 9,60,000 | pass |
| curly_quotes_fixed_term | Curly quotes in the contract, straight quotes in the extraction; fixed term that ends in two days | pass |

## What the failures mean

One expectation was corrected after the first run because the case was wrong: curly_quotes_fixed_term expected nothing urgent, but the courier contract ends on 31 December, two days after the as-of date, so flagging its expiry as urgent is right. It now checks that.

Two real gaps remain. A field whose quote exists in the contract but says something else (the quote says 30 days, the field says 60) passes, because the script checks that the quote is in the contract, not that the number in the quote matches the field. That is the more serious gap, since a wrong notice period moves the renewal deadline. And auto_renew given as the string "yes" is read as true without a warning, where the schema asks for a boolean. No script was changed for these files.
