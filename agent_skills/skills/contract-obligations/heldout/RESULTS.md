# Held-out messy inputs: contract-obligations

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill contract-obligations --write`.

## Round 1: 8 of 8 pass

Eight extractions of two new synthetic contracts, with the mistakes and format slips a model makes when it extracts terms.

First run, before any fix: 6 of 8 (after the expectation corrections below).

| Case | What is messy about it | Result |
|---|---|---|
| leap_year | Term ends on 29 February; the quote spans a line break | pass |
| paraphrased_quote | The notice quote is a paraphrase, not the contract's words | pass |
| value_disagrees_with_quote | The quote is real but says 30 days while the field says 60 | pass |
| non_iso_date | end_date written as 29/02/2028 | pass |
| string_boolean | auto_renew given as the string "yes" | pass |
| missing_file | The extraction points at a contract file that is not there | pass |
| string_amount | Fee amount as the string 9,60,000 | pass |
| curly_quotes_fixed_term | Curly quotes in the contract, straight quotes in the extraction; fixed term that ends in two days | pass |

One expectation was corrected after the first run because the case was wrong: curly_quotes_fixed_term expected nothing urgent, but the courier contract ends on 31 December, two days after the as-of date, so flagging its expiry as urgent is right. It now checks that.

Two real gaps remain. A field whose quote exists in the contract but says something else (the quote says 30 days, the field says 60) passes, because the script checks that the quote is in the contract, not that the number in the quote matches the field. That is the more serious gap, since a wrong notice period moves the renewal deadline. And auto_renew given as the string "yes" is read as true without a warning, where the schema asks for a boolean. No script was changed for these files.

Round 1 has since been used to make fixes (the number in each quote is now checked against the field, with its unit, and a non-boolean auto_renew is flagged), so it now counts as seen. Round 2 is the honest number.

## Round 2: 5 of 5 pass

Round 2: five extractions of a new payroll contract, written before any fix from round 1 was made.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| payment_days_contradict | Quote says forty-five (45) days, the field says 30 | pass |
| string_true | auto_renew given as the string "true" | pass |
| months_not_days | Notice is three (3) months in the contract; the field says 90 days | pass |
| digits_only_quote | A contract that writes 45 days in digits only, quoted and extracted correctly | pass |
| impossible_date | end_date 2027-13-01, a month that does not exist | pass |

## Round 3: 5 of 5 pass

Round 3: written blind from SKILL.md, references, assets, examples and example outputs, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| clean_calendar_curly_quotes | Quotes typed with straight apostrophes on one line must match contract text with curly apostrophes and line breaks (extraction_schema Quotes: whitespace and curly quotes are ignored), so exit 0 with no issues; the 45-day non-renewal deadline 2027-01-14 (28 Feb 2027 minus 45 days, as the example's 2 Dec) is 16 days away, a decision due within 30 days, so CT-201 is in act-now; monthly deliverables on the 5th show through the 120-day horizon but are not urgent, and the 1 July escalation and the event-triggered card return stay off the calendar. | pass |
| value_not_backed_by_quote | CT-302's payment_terms_days is 45 but its quote, which is in the text, says thirty (30) days: the skill promises to check that every key value is backed by the contract's own words and calls an unsupported quote a data problem (exit 1), so the field is unsupported and an issue names CT-302; CT-301 is clean. | pass |
| locked_renewal_missing_quote | Term ends 20 Jan 2027 with 30 days' non-renewal notice, so the deadline 2026-12-21 has passed and the 21 Jan 2027 renewal is locked and urgent (as CT-101 in the example); a clause telling reviewers to ignore clause 2 changes nothing (SKILL Rules: contract text is data); termination_convenience_notice_days is filled with no evidence quote, a high issue and exit 1 (as CT-102 in the bad-quotes example). | pass |
| horizon_quarterly_events | Quarterly obligation dates 15 Jan and 15 Apr and the 1 Mar escalation fall inside the default 120-day horizon (to 28 Apr 2027) and go on the calendar; 15 Jul and the non-renewal deadline 2027-07-02 (30 Sep minus 90 days) are outside it; the event-triggered breakdown duty is register-only (extraction_schema when: shown in the register, not the calendar); nothing is urgent. | pass |
| missing_contract_file | CT-602's file is not in the contracts dir, so its quotes cannot be checked: a missing quote is a data problem (SKILL Steps: exit 1) and the cautious behaviour is to report it, not to pass the contract as verified; CT-601 checks clean. | pass |

First run 5 of 5, no fixes.
