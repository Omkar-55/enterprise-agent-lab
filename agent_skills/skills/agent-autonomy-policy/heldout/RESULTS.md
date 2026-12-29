# Held-out messy inputs: agent-autonomy-policy

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill agent-autonomy-policy --write`.

## Round 1: 5 of 5 pass

Round 1: messy inputs and expected results written from the skill's specification, before the script existed. Pushed before the script's first run on them.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| undo_and_money_words | Undo written Yes, No and 'within 24 hours'; money written ₹2,500; error rates with % | pass |
| unknown_reach | Reach written 'partners portal', which the policy doesn't know: treated as public, and said | pass |
| no_evidence | A low-risk step with no eval results: it needs a person until tested | pass |
| never_cases | Sensitive data to an outside party, and a payment above the never-alone limit | pass |
| excel_headers | Saved from Excel: byte-order mark, headers in title case, a blank last line | pass |

5 of 5 on the first run. The files and expected results were written from the specification and pushed before the script existed, but the same person then wrote the script, so this is a check that the script does what its specification says, not a blind test.

## Round 2: 5 of 5 pass

Round 2: written blind from SKILL.md, references, assets, examples and one example output, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 2 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| loose_headers_and_limits | Loosely written headers (Undo?, Max Money (INR), Error Rate (%)) and values (Yes/YES, Client/Vendor/Team/Own aliases, PII, Rs. 12,000, 0.5%) must be read (SKILL.md Inputs; levels.md Reading the inputs). Irreversible+customer -> approve; reversible but > approve_each_above_inr 10000 -> approve; > never_alone_above_inr 500000 -> never; internal/reversible/no money at 1.8% (auto allows 2%) -> auto; exactly 50 cases at exactly 2.0% passes ('at least', 'at or under'); 49 cases holds auto_log at approve. Error cost = per_day x 30 x rate x max_money (levels.md). | pass |
| unknown_reach_and_data | Unknown reach is read as public and unknown data as sensitive, and listed in warnings (levels.md Reading the inputs; SKILL.md Rules). So an unknown channel with no data -> approve (result is public); unknown data kept internal and reversible -> auto_log, not never (never needs data to leave the company); both unknown -> never. Aliases: client+KYC is sensitive data reaching a customer -> never; partner=external + customer data=personal, reversible -> auto_log (assets/autonomy_policy.json). | pass |
| evidence_boundaries_unclear_undo | An undo answer that is neither yes, no nor a window ('depends on plan') is read as not reversible and said (levels.md; SKILL.md Rules) -> approve for a customer step. Windows ('within 2 days', 'within 24 hours') are reversible. auto_log allows at most 1%: 1.0% with exactly 50 cases passes, 1.1% is held at approve with a step-down test; no tested cases on an auto action holds it at approve with a test to step down (levels.md Evidence; example output wording '50+ cases ... at most 1%'). | pass |
| money_limit_edges | Limits are 'more than': exactly 10,000 is not above approve_each_above_inr, so a reversible money step stays auto_log (as waive_late_fee in the example output), 10,001 goes to approve; exactly 5,00,000 irreversible is approve (moves money, not above never_alone_above_inr), 500001 is never (levels.md table; assets). Error costs: 20x30x0.25%x10000=15000; 20x30x0.25%x10001=15001.5; 1x30x0.5%x500000=75000; 200x30x0.6%x1500=54000 (levels.md The error cost). | pass |
| amount_not_a_number | An amount written in words is not a number, and levels.md says a value that is not a number stops the run; it must not be read as 0 (which would soften the level). | pass |

First run 2 of 5. Every miss was the exit code: the cases expected 0 and the script exits 1 when an action is never-alone, which SKILL.md did not say. All other checks passed, including the money limits at their exact edges, unknown reach and data read as riskier, and error costs. SKILL.md now states the exit codes and the three checks were corrected (see corrected). Fixes were made from this round, so it now counts as seen.
