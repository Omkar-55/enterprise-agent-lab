# Held-out messy inputs: contract-obligations

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill contract-obligations --write`.

## Round 1: 6 of 8 pass

Eight extractions of two new synthetic contracts, with the mistakes and format slips a model makes when it extracts terms.

First run, before any fix: 6 of 8 (after the expectation corrections below).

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

One expectation was corrected after the first run because the case was wrong: curly_quotes_fixed_term expected nothing urgent, but the courier contract ends on 31 December, two days after the as-of date, so flagging its expiry as urgent is right. It now checks that.

Two real gaps remain. A field whose quote exists in the contract but says something else (the quote says 30 days, the field says 60) passes, because the script checks that the quote is in the contract, not that the number in the quote matches the field. That is the more serious gap, since a wrong notice period moves the renewal deadline. And auto_renew given as the string "yes" is read as true without a warning, where the schema asks for a boolean. No script was changed for these files.

## Round 2: 2 of 5 pass

Round 2: five extractions of a new payroll contract, written before any fix from round 1 was made.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| payment_days_contradict | Quote says forty-five (45) days, the field says 30 | fail: `issues contains "payment_terms_days"` got `[]` |
| string_true | auto_renew given as the string "true" | fail: `issues contains "auto_renew"` got `[]` |
| months_not_days | Notice is three (3) months in the contract; the field says 90 days | fail: `issues contains "non_renewal_notice_days"` got `[]` |
| digits_only_quote | A contract that writes 45 days in digits only, quoted and extracted correctly | pass |
| impossible_date | end_date 2027-13-01, a month that does not exist | pass |
