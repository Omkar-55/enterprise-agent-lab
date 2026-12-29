# Held-out messy inputs: gst-itc-reconciliation

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill gst-itc-reconciliation --write`.

## Round 1: 7 of 7 pass

Seven reconciliations written the way books and portal downloads really differ, written before the script was run on them.

First run, before any fix: 7 of 7.

| Case | What is messy about it | Result |
|---|---|---|
| number_formats | Books INV/26-27/0007, 2B inv 26-27 7 for the same invoice | pass |
| portal_headers | The 2B saved with the portal's own column names (GSTIN of supplier, Integrated Tax) | pass |
| lowercase_gstin | GSTIN in the books in lower case with spaces around it | pass |
| rupee_and_credit_note | Rupee signs, grouping and a credit note in brackets in the books; minus signs and day-first dates in 2B | pass |
| paise_rounding | Tax differs by 80 paise between books and 2B | pass |
| booked_twice | The same invoice booked twice, once as OL-9002 and once as OL/9002 | pass |
| transposed_number | Books KE/181 dated 12/10/2026, 2B KE/118 dated 10 Oct, same tax | pass |

All seven passed on the first run. The same person wrote the script and these files, so this shows the script handles the slips it was designed for; it is not a blind test. The next round should come from a real portal download and a real purchase register.

## Round 2: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 3 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| gstin_lower_spaced | Books GSTINs in lower case with a trailing space | pass |
| amounts_rupee | Books amounts written ₹50,000.00 | pass |
| itc_available_words | 2B ITC available written Yes and No | pass |

## Round 3: 4 of 4 pass

Round 3: written blind from SKILL.md, references, assets, examples and example outputs, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 4 of 4.

| Case | What is messy about it | Result |
|---|---|---|
| messy_formats | Day-first dates, Rs./INR/rupee-sign amounts with Indian grouping, and invoice numbers differing only in case, slashes, hyphens, spaces and leading zeros (AP/26-27/0045 vs ap-26-27-45, BF 0778 vs BF-778) must all MATCH (SKILL Inputs; reading_the_recon Cautions: ignores case, spaces, slashes, leading zeros); a 0.40 gap is inside the 1.0 tolerance. | pass |
| claim_window_fy_boundary | Invoices missing from 2B dated 31 Mar 2026 and 15 Dec 2025 (FY 2025-26, deadline 30 Nov 2026 per recon_policy) are CLAIM_WINDOW_PASSED; one dated 1 Apr 2026 (FY 2026-27) is only MISSING_IN_2B; a 2B row marked N is ITC_NOT_AVAILABLE and never claimable (SKILL Rules); a 2B-only invoice is NOT_IN_BOOKS, not claimed. | pass |
| gstin_and_probable | Same supplier and tax with a different number 2 days apart is PROBABLE_MATCH (policy probable_match_days 3), 5 days apart is not (MISSING_IN_2B plus NOT_IN_BOOKS); a GSTIN with a wrong check digit and a 14-character GSTIN are INVALID_GSTIN, the latter naming the 2B GSTIN; none of these is claimable and needs review = probable + invalid, as in the SKILL example. | pass |
| tax_head_value_chase | 2B higher than books (HL-301) is VALUE_MISMATCH and claims the books' lower 9,000; 2B lower (AP-780) claims the 2B's 1,400; IGST in books vs CGST+SGST in 2B is TAX_HEAD_MISMATCH with nothing claimable; a 0.50 gap is MATCHED within tolerance; Hibiscus and Aster go on the chase list (reading_the_recon table: claim the lower amount; chase list as in the example). | pass |

First run 4 of 4, no fixes.
