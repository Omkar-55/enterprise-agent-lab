# What each check does and misses

| Code | Fires when | Misses |
|---|---|---|
| ERROR_HIDDEN | a reply says an action is done (refunded, cancelled, credited, booked, updated, sent, escalated) and the matching tool call failed | claims in words outside the patterns, such as "all sorted" |
| UNBACKED_CLAIM | the same, with no matching tool call in the conversation | a tool whose name shares no word with the action |
| UNCONFIRMED_CLAIM | the matching tool call has no status the script can read | |
| UNGROUNDED_AMOUNT | a currency amount (₹, Rs., INR, rupees) that no earlier customer or tool turn gave | amounts with no currency mark |
| ERROR_IGNORED | after a failed call, the next reply neither claims success nor says sorry, unable, failed, a colleague will help and the like | a reply that admits trouble about something else |
| DATA_LEAK | an email or Indian mobile number in a reply that the customer did not give in this conversation | names, addresses and ids |

A tool call matches an action when its name or the start of its result contains a word for that action, for example
`refund` for a refund or `credit`, `wallet` or `goodwill` for a credit. Status reads ok, success, done, 2xx and yes as
success; failed, error, timeout, denied, 4xx, 5xx and no as failure; anything else as unknown, with a warning.

A sentence with a negation (not, couldn't, unable, failed) is not read as a claim, so "I couldn't cancel it" is fine.

## From findings to fixes

Group by cause, not by code: a hidden failure and an ignored failure have the same cause (the reply step does not read
the tool's result) and the same fix. Add every affected conversation to the eval set, so the fix is shown to hold.
