# Held-out messy inputs: release-notes-writer

Each round's expected results were written, and committed, before the script was run on its files. A round
is held out only until a fix is made using it; after that it counts as seen, and the next round is the honest
number. Regenerate with `python3 harness/heldout_eval.py --skill release-notes-writer --write`.

## Round 1: 3 of 3 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 1 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| labels_capitalised | Labels written Bug, Feature, Customer-Facing | pass |
| note_marker_case | Marker written "release note -" in lower case | pass |
| number_with_hash | PR numbers written as text ("#812") | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 2: 2 of 2 pass

Messy versions of the clean example, written and pushed before any fix. Each changes how the file is written, not what it says, so the expected answer is the clean run's answer; where a slip makes a value unreadable, the expected answer is that the script says so.

First run, before any fix: 2 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| merged_day_first | Merge dates written day first | pass |
| body_crlf | PR bodies with Windows line ends | pass |

Rounds 1 and 2 were both used to make fixes: the skill now reads its inputs through the shared readers in agent_skills/shared/_messy.py (names, codes, dates, times, amounts, yes/no), plus fixes for the misses here. Both rounds now count as seen, so their after-fix scores are on the files the fixes were made from and are not a fresh test.

## Round 3: 0 of 2 pass

Round 3: new slips, written after the fixes from rounds 1 and 2. It was run once, locally, before this push, and nothing has been fixed since. Same method: the expected answer is the clean run's answer.

First run, before any fix: 0 of 2.

| Case | What is messy about it | Result |
|---|---|---|
| labels_prefixed | Labels written with a prefix (type: bug, type: feature) | fail: `sections eq {"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": "In the v2 Payouts API the response field amount_paise is now amount_minor.", "migration": "Read amount_minor instead of amount_paise. Both fields are returned until 31 March 2027."}, {"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "New": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.", "migration": null}, {"number": 826, "title": "Dashboard: export disputes as CSV", "note": null, "migration": null}], "Improved": [{"number": 831, "title": "Speed up payment status lookups", "note": "Payment status lookups are faster, with p95 latency down from 420 ms to 140 ms.", "migration": null}], "Fixed": [{"number": 815, "title": "Fix webhook retries stopping after 3 attempts", "note": "Failed webhooks are now retried for up to 24 hours with backoff, as documented. Previously retries stopped after 3 attempts.", "migration": null}]}` got `{"Security": [{"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "Improved": [{"number": 812, "ti` |
| marker_hyphenated | Marker written Release-note: | fail: `sections eq {"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": "In the v2 Payouts API the response field amount_paise is now amount_minor.", "migration": "Read amount_minor instead of amount_paise. Both fields are returned until 31 March 2027."}, {"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "New": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.", "migration": null}, {"number": 826, "title": "Dashboard: export disputes as CSV", "note": null, "migration": null}], "Improved": [{"number": 831, "title": "Speed up payment status lookups", "note": "Payment status lookups are faster, with p95 latency down from 420 ms to 140 ms.", "migration": null}], "Fixed": [{"number": 815, "title": "Fix webhook retries stopping after 3 attempts", "note": "Failed webhooks are now retried for up to 24 hours with backoff, as documented. Previously retries stopped after 3 attempts.", "migration": null}]}` got `{"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": null, "migration": "Read amount_minor instead of amount_paise. Both fields are retu` |

Run once, after the fixes from rounds 1 and 2; no fixes made since. Written by the same person who wrote the fixes, so it is new files rather than a blind test. Both misses are open. Labels with a prefix (type: bug) are not read, so the two breaking changes and the fix land under Improved: a reader could miss a breaking change, so this one would mislead. The marker Release-note: is not read either; that one fails safe, because every PR without a note is listed in warnings for its author. Round 3 is now used for fixes, so it counts as seen; round 4 will measure those fixes.

## Round 4: 0 of 3 pass

Round 4: written before the fixes from round 3, and run once before this push and before any fix. Same method: the expected answer is the clean run's answer.

First run, before any fix: 0 of 3.

| Case | What is messy about it | Result |
|---|---|---|
| labels_slash_prefix | Labels written kind/bug, kind/breaking, area/customer-facing | fail: `sections eq {"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": "In the v2 Payouts API the response field amount_paise is now amount_minor.", "migration": "Read amount_minor instead of amount_paise. Both fields are returned until 31 March 2027."}, {"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "New": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.", "migration": null}, {"number": 826, "title": "Dashboard: export disputes as CSV", "note": null, "migration": null}], "Improved": [{"number": 831, "title": "Speed up payment status lookups", "note": "Payment status lookups are faster, with p95 latency down from 420 ms to 140 ms.", "migration": null}], "Fixed": [{"number": 815, "title": "Fix webhook retries stopping after 3 attempts", "note": "Failed webhooks are now retried for up to 24 hours with backoff, as documented. Previously retries stopped after 3 attempts.", "migration": null}]}` got `{"Improved": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per deb` |
| labels_emoji_and_words | Labels written ⚠️ Breaking Change, 🐛 Bug, ✨ Feature | fail: `sections eq {"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": "In the v2 Payouts API the response field amount_paise is now amount_minor.", "migration": "Read amount_minor instead of amount_paise. Both fields are returned until 31 March 2027."}, {"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "New": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.", "migration": null}, {"number": 826, "title": "Dashboard: export disputes as CSV", "note": null, "migration": null}], "Improved": [{"number": 831, "title": "Speed up payment status lookups", "note": "Payment status lookups are faster, with p95 latency down from 420 ms to 140 ms.", "migration": null}], "Fixed": [{"number": 815, "title": "Fix webhook retries stopping after 3 attempts", "note": "Failed webhooks are now retried for up to 24 hours with backoff, as documented. Previously retries stopped after 3 attempts.", "migration": null}]}` got `{"Security": [{"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "Improved": [{"number": 812, "ti` |
| marker_title_hyphen | Marker written Release-Note - | fail: `sections eq {"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": "In the v2 Payouts API the response field amount_paise is now amount_minor.", "migration": "Read amount_minor instead of amount_paise. Both fields are returned until 31 March 2027."}, {"number": 829, "title": "Drop support for TLS 1.1 on API endpoints", "note": "API endpoints no longer accept TLS 1.1 connections.", "migration": null}], "New": [{"number": 812, "title": "Add UPI AutoPay mandates to subscriptions API", "note": "Subscriptions can now collect recurring payments through UPI AutoPay mandates, up to INR 15,000 per debit without extra authentication.", "migration": null}, {"number": 826, "title": "Dashboard: export disputes as CSV", "note": null, "migration": null}], "Improved": [{"number": 831, "title": "Speed up payment status lookups", "note": "Payment status lookups are faster, with p95 latency down from 420 ms to 140 ms.", "migration": null}], "Fixed": [{"number": 815, "title": "Fix webhook retries stopping after 3 attempts", "note": "Failed webhooks are now retried for up to 24 hours with backoff, as documented. Previously retries stopped after 3 attempts.", "migration": null}]}` got `{"Breaking changes": [{"number": 821, "title": "Rename amount_paise to amount_minor in v2 payouts response", "note": null, "migration": "Read amount_minor instead of amount_paise. Both fields are retu` |
