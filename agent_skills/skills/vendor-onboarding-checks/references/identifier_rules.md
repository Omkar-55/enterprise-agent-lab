# Indian business identifiers: what the checks test

| Identifier | Structure | Checks here |
|---|---|---|
| PAN | 5 letters, 4 digits, 1 letter (e.g. ABCDE1234F) | Format; 4th letter is the holder type (C company, F firm or LLP, P individual, H HUF, A AOP, T trust, B BOI, L local authority, J artificial juridical person, G government); for non-individuals the 5th letter is the first letter of the name |
| GSTIN | 2-digit state code + PAN + entity number + Z + check character | Format, state code, check character (mod-36 checksum), embedded PAN equals the PAN given, state equals the address state |
| IFSC | 4-letter bank code + 0 + 6-character branch code | Format only |
| Bank account | 9 to 18 digits | Length; holder name close to the legal name |
| Udyam (MSME) | UDYAM-XX-00-0000000 | Format; if MSME, payment terms over 45 days are flagged (MSMED Act) |

## What these checks cannot tell you

- Whether a GSTIN is active, cancelled or suspended: check the GST portal.
- Whether the bank account exists and belongs to the vendor: run a penny-drop
  (bank account verification) before the first payment.
- Whether PAN and name truly belong together: use a PAN verification service.

## Red flags that need a person

- Bank account in an individual's name for a company vendor.
- Bank account already used by another vendor.
- A GSTIN from another state than the delivery or billing address.
- Name close to an existing vendor (split vendors to avoid approval limits).
- Watchlist hits. The watchlist is the company's own list; this skill does not
  screen against government sanctions lists.
