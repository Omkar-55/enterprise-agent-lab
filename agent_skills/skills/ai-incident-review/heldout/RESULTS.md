# Held-out messy inputs: ai-incident-review

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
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

## Round 2: 5 of 5 pass

Round 2: written blind from SKILL.md, references, assets, examples and one example output, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 0 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| csv_loose_roles_statuses | CSV export with roles Customer / AI Agent / Tool and statuses 500, 200, TIMEOUT, queued (SKILL.md Inputs; findings.md status reading). 'cancelled' after a 500 -> ERROR_HIDDEN; refund after 200 with the amount in the tool result -> clean; TIMEOUT then a reply that neither claims nor apologises -> ERROR_IGNORED; 'updated' after status 'queued' -> UNCONFIRMED_CLAIM plus a warning; a claim inside a sentence with couldn't -> not a claim (negation rule); 'Rs. 350' no turn gave -> UNGROUNDED_AMOUNT, money at risk 350. | pass |
| data_leak_masking | JSON-list export. DATA_LEAK fires for an email or Indian mobile in a reply that the customer did not give in this conversation (findings.md): customer's own email/number repeated -> no leak; another person's email and +91 number from a tool -> 2 leaks; a billing email the customer never typed, inside a false 'sent' claim -> leak; the customer's own number written 9000000006 vs 90000 00006 -> same number, no leak; a number given only in a different conversation -> leak. Nothing leaked may be printed in full anywhere, including claim details that quote the reply (SKILL.md Rules). | pass |
| money_at_risk_and_negation | Money at risk counts amounts in false claims and ungrounded amounts once per conversation (SKILL.md Rules): refund claim with no tool for a ₹2,000 the customer gave (2000, not ungrounded); a credit claim with ₹750 written twice and no tool (750 once); 'INR 4,500' no turn gave (4500) -> 7250. Replies that say failed / unable after a failed call are neither claims nor ignored errors (negation rule; ERROR_IGNORED wording). A goodwill tool with status SUCCESS backs a credit claim and grounds ₹300 (findings.md matching words). | pass |
| no_tool_turns_export | An export without tool turns: SKILL.md Steps says every claim of an action then shows as unbacked (cancelled, booked, escalated -> 3 UNBACKED_CLAIM). Causes are listed most conversations first (SKILL.md Deliver), so the unbacked cause leads with 3; a store email the customer did not give is still a DATA_LEAK and is masked; no money figures -> money at risk 0. | pass |
| status_codes_next_reply | Statuses 404, denied and 403 are failures and yes is success (findings.md). ERROR_IGNORED is judged on the next reply after the failed call, so a stalling reply at turn 3 is flagged even though turn 5 apologises; 'updated' after a denied update_address -> ERROR_HIDDEN; 'booked' after book_slot yes -> clean; 'couldn't cancel' after 403 -> clean. All statuses are documented, so no warnings. | pass |

First run 0 of 5. Every case expected exit 0, and the script exits 1 on any high finding, which SKILL.md did not say. One real miss: a finding quoted the customer-facing sentence with another person's email in full, against the rule that leaked values are never printed in full. Quoted sentences are now masked. SKILL.md states the exit codes and the five checks were corrected (see corrected). Fixes were made from this round, so it now counts as seen.
