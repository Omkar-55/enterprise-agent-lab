# Held-out messy inputs: agent-autonomy-policy

Each round's expected results were written, and committed, before the script was run on its files. A round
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
