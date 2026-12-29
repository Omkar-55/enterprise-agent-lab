# Held-out messy inputs: pii-exposure-check

Each round was pushed before any fix that used it, which the commit history shows. It does not show whether the
expected results were written before the script first ran on the files; for many rounds the two arrived together. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill pii-exposure-check --write`.

## Round 1: 8 of 8 pass

Eight files with personal data written the ways it really turns up, and two that only look like it, written before the script was run on them.

First run, before any fix: 8 of 8.

| Case | What is messy about it | Result |
|---|---|---|
| aadhaar_in_text | An Aadhaar number with no spaces inside a sentence in a plain text file | pass |
| aadhaar_fails_check | A 12-digit reference that fails the Aadhaar check digit | pass |
| card_with_dashes | A card number written with dashes in a complaint | pass |
| phone_formats | Three ways of writing the same mobile number, going to a vendor | pass |
| aadhaar_internal_masked | Aadhaar for an internal team, which may take it masked; masked copy requested | pass |
| dob_vendor | A date of birth column going to a vendor, whose policy blocks it | pass |
| empty_file | An empty file | pass |
| company_pan | A company's PAN (fourth letter C), not a person's | pass |

All eight passed on the first run. The same person wrote the script and these files, so this shows it handles the cases it was designed for; it is not a blind test. Known gaps it is not tested on here: names, addresses and health details in free text, landline numbers, and ids from other countries.

After the first run, the Aadhaar-like values in these files were replaced with UIDAI's published test numbers, so that no sample could be a real person's number; the cases and expected results did not change, and all eight still pass.

## Round 2: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 3 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| phone_dashes | Mobiles written +91-90000-00001 | pass |
| email_capitals | Emails written in capitals | pass |
| bom_crlf | Export saved with a byte-order mark and Windows line ends | pass |

The phone_dashes file was first written with the landline 080 0000 0000 turned into a mobile-shaped number by mistake; the sample-number test caught it before any fix, and with the corrected file the first run is 3 of 3 (2 of 3 was recorded in the first push).

## Round 3: 5 of 5 pass

Round 3: written blind from SKILL.md, references, assets, examples and example outputs, by a helper that did not see the script. Pushed before the script was run on it.

First run, before any fix: 5 of 5.

| Case | What is messy about it | Result |
|---|---|---|
| llm_redact_only | Three emails, three mobiles in different spellings, dates of birth and a company PAN (fourth letter C, so likely not certain, references Confidence) are all in the llm policy's redact list and none in its block list, so the verdict is redact first, neither share nor do not share; full values never appear in the output (description: values are never shown in full). | pass |
| possible_in_blocked_kind_vendor | A 12-digit invoice_no that passes Verhoeff and a 16-digit transaction_id that passes Luhn sit in id-named columns, so both are possible (low), not certain (description; references Confidence); for a vendor both kinds are blocked and a possible finding in a blocked kind stops the share (SKILL Rules), so the verdict is not share. | pass |
| failed_checks_not_blocked | A 12-digit number that fails the Verhoeff check, a 16-digit number that fails Luhn and a 12-digit order number that fails both are not Aadhaar or card findings (description: Aadhaar with its Verhoeff check digit, cards with the Luhn check), so for llm only the emails matter: redact first, not do not share. | pass |
| chat_log_internal | Plain-text chat log (SKILL Inputs: CSV or plain text) with an email, mobile, a valid Aadhaar written with spaces and a bank account next to an IFSC; for internal, only card is blocked and Aadhaar is redact (sharing_policy), so the verdict is redact first; full values never shown. | pass |
| vendor_dob_block | A dob column in three date formats is a date of birth, which the vendor policy blocks even masked (sharing_policy), so the verdict is do not share and the reason names dob; customer_since dates are not dates of birth. | pass |

First run 5 of 5, no fixes.
