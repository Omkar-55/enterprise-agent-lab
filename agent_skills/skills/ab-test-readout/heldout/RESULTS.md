# Held-out messy inputs: ab-test-readout

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill ab-test-readout --write`.

## Round 1: 0 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| counts_as_text | User and success counts written as text with commas ("50,112") | crash |
| arm_names_capitalised | Arms written Control and Treatment in the counts | fail: `decisions.treatment.decision eq "ship_with_caution"` got `null` |
| split_in_percent | Expected split written 50 and 50 | fail: `decisions eq {"treatment": {"decision": "ship_with_caution", "primary_significant_after_correction": true, "reasons": ["order_conversion +9.4% (95% CI +3.3% to +15.4%)", "guardrail return_rate not yet ruled out: could be up to 17.8% worse"]}}` got `{"treatment": {"decision": "invalid", "primary_significant_after_correction": true, "reasons": ["sample ratio mismatch (p=0); fix assignment before reading results", "guardrail return_rate not yet rul`; `srm.mismatch eq false` got `true` |

## Round 2: 0 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| direction_words | Guardrail direction written "lower is better" | fail: `decisions eq {"treatment": {"decision": "ship_with_caution", "primary_significant_after_correction": true, "reasons": ["order_conversion +9.4% (95% CI +3.3% to +15.4%)", "guardrail return_rate not yet ruled out: could be up to 17.8% worse"]}}` got `{"treatment": {"decision": "ship_with_caution", "primary_significant_after_correction": true, "reasons": ["order_conversion +9.4% (95% CI +3.3% to +15.4%)", "guardrail return_rate not yet ruled out: c` |
| bom | File saved with a byte-order mark | fail: `decisions eq {"treatment": {"decision": "ship_with_caution", "primary_significant_after_correction": true, "reasons": ["order_conversion +9.4% (95% CI +3.3% to +15.4%)", "guardrail return_rate not yet ruled out: could be up to 17.8% worse"]}}` got `null`; `srm.mismatch eq false` got `null` |
