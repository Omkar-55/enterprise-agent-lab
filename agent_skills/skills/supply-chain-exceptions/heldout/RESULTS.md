# Held-out messy inputs: supply-chain-exceptions

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill supply-chain-exceptions --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| po_dates_day_first | PO dates written day first (24/12/2026) | pass |
| status_title_case | Shipment status written In Transit and Delivered | pass |
| sku_case_spaces | Inventory SKUs in lower case with a trailing space | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| qty_grouped | PO quantities written 4,000 | pass |
| po_headers_title_case | PO headers written PO Id, Qty Ordered, Promised Date | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 3: 1 of 2 pass

Round 3: new slips, written after the fixes from rounds 1 and 2. It was run once, locally, before this push, and nothing has been fixed since. Same method: the expected answer is the clean run's answer.

First run, before any fix: 1 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| shipment_dates_day_first | Shipment ETAs and last scan written day first (27/12/2026 18:00) | fail: `counts eq {"critical": 2, "high": 2, "medium": 3, "low": 2}` got `null` |
| inventory_grouped | Inventory figures written 1,100 | pass |

Run once, after the fixes from rounds 1 and 2; no fixes made since. Written by the same person who wrote the fixes, so it is new files rather than a blind test. The one miss fails safe: a last-scan time written 27/12/2026 18:00 stops the run with a one-line error naming the shipment, instead of being read.
