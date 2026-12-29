# Held-out messy inputs: supply-chain-exceptions

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill supply-chain-exceptions --write`.

## Round 1: 2 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| po_dates_day_first | PO dates written day first (24/12/2026) | pass |
| status_title_case | Shipment status written In Transit and Delivered | pass |
| sku_case_spaces | Inventory SKUs in lower case with a trailing space | fail: `counts eq {"critical": 2, "high": 2, "medium": 3, "low": 2}` got `{"critical": 4, "medium": 6, "low": 1}` |

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| qty_grouped | PO quantities written 4,000 | pass |
| po_headers_title_case | PO headers written PO Id, Qty Ordered, Promised Date | pass |
