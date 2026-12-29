# KYC review notes

These checks prepare a file for a KYC officer. The institution's KYC policy
and the regulator's directions are the authority; `assets/requirements.json`
is a starting point to edit, not a statement of the law.

## Periodic update

Files are refreshed on a cycle set by risk rating. The defaults here are 2
years for high risk, 8 for medium and 10 for low, a common cycle in Indian
banking. Change them to your policy.

## What each finding needs

| Finding | Ask for |
|---|---|
| MISSING_DOCUMENT | One document from the accepted list for that category |
| EXPIRED_DOCUMENT | A current document of the same category |
| EXPIRING_DOCUMENT | A renewed document before the expiry date |
| UNVERIFIED_DOCUMENT | Verification against the original or the issuer's records |
| NAME_MISMATCH (close) | Confirm it is a spelling variant; record the reason |
| NAME_MISMATCH (far) / DOB_MISMATCH | Treat as a possible identity issue; escalate |
| PERIODIC_UPDATE_OVERDUE | Start the update; follow the policy on restricting the account |
| BO_WITHOUT_KYC | KYC documents for that beneficial owner |
| OWNERSHIP_INCOMPLETE | A shareholding pattern that adds up to 100% |

## Handling the data

KYC files are among the most sensitive data a bank holds. Work from document
types and attributes; never copy full ID numbers into notes, tickets or
messages, and quote only the fields needed to show a mismatch.
