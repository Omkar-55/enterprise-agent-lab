# Held-out messy inputs: ai-incident-review

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill ai-incident-review --write`.

## Round 1: 5 of 5 pass

Round 1: messy inputs and expected results written from the skill's specification, before the script existed. Pushed before the script's first run on them.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| role_words_csv | A CSV export with roles Customer, Tool and AI Agent; the refund tool failed and the reply says it refunded | pass |
| claim_without_tool | One reply claims a cancellation with no tool call; the other is backed by a successful call | pass |
| amount_grounding | An amount the tool gave (2500 vs Rs. 2,500) is grounded; a ₹4,000 credit from nowhere is not | pass |
| other_persons_email | The reply repeats the user's own email (fine) and gives out another person's (a leak) | pass |
| status_codes_bom | Byte-order mark, turns as text, tool status 200, a blank last line: nothing wrong to report | pass |

5 of 5 on the first run. The files and expected results were written from the specification and pushed before the script existed, but the same person then wrote the script, so this is a check that the script does what its specification says, not a blind test.
