# Held-out messy inputs: vendor-onboarding-checks

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill vendor-onboarding-checks --write`.

## Round 1: 5 of 5 pass

Five vendor requests with the slips onboarding forms really have, written and pushed before any fix.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| lowercase_ids | PAN and GSTIN typed in lower case with spaces around them | pass |
| ifsc_lower | IFSC in lower case with a trailing space | pass |
| shared_bank_account | Bank account already on file for a different vendor | pass |
| abbreviated_account_name | Account name KESTREL FABRICATION PVT. LTD. for Kestrel Fabrication Private Limited | pass |
| watchlist_spacing | A director on the watchlist, written in lower case with a double space | pass |

Round 1 passed in full, so it gave nothing to fix.

## Round 2: 4 of 4 pass

Round 2: four new vendor requests, written and pushed with round 1, before any fix.

First run, before any fix: 1 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| gstin_inner_spaces | GSTIN written in groups with spaces inside it | pass |
| dashed_bank_account | Bank account written with dashes, the same as one already on file | pass |
| ms_prefix | Account name M/s Kestrel Fabrication Pvt Ltd | pass |
| watchlist_surname_first | A watchlist director written surname first: Lokande, Arvind | pass |

Three misses on new files, none found by round 1: a GSTIN typed in groups with spaces is rejected, a bank account written with dashes is not matched to the same account already on file, and a watchlist name written surname first is not matched. Round 2 is now used for fixes, and round 3 measures them.

Round 2 has since been used to make fixes, so it now counts as seen. Round 3 is the honest number.

## Round 3: 3 of 3 pass

Round 3: three new vendor requests, written and pushed before the round 2 fixes.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| gstin_hyphens | GSTIN written with hyphens between its parts | pass |
| account_spaces | Bank account written in groups of four, the same as one on file | pass |
| watchlist_caps_reversed | Watchlist director written LOKANDE ARVIND | pass |

3 of 3 after the fixes from round 2 (1 of 3 before): PAN, GSTIN and IFSC are compared with spaces, hyphens and dots removed; bank accounts likewise; names are compared in any word order.
