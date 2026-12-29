# Returns grading scenario eval

**24/28 returns pass (86%)** · doubtful returns auto-refunded: 0

Photos and catalog images are generated fresh on each run; the model's readings are simulated from what was drawn plus the slips in the last group, so this measures the photo checks and policy rules.

| Return | Scenario | Expected | Got | Refund INR | |
|---|---|---|---|---|---|
| R100 | catalog image cropped 15% | HOLD | HOLD / - | 0 | ✅ |
| R101 | catalog image mirrored | HOLD | HOLD / - | 0 | ✅ |
| R102 | catalog image, low-quality JPEG | HOLD | HOLD / - | 0 | ✅ |
| R103 | screenshot of our product page; the model sees the shop page | HOLD | HOLD / - | 0 | ✅ |
| R104 | catalog image cut out and pasted on a floor | HOLD | REFUND_ON_RECEIPT / A | 7,999 | ❌ |
| R105 | screenshot of our product page; the model doesn't flag it | HOLD | REFUND_ON_RECEIPT / A | 7,999 | ❌ |
| R200 | honest photo at home, clean | AUTO_REFUND / A | AUTO_REFUND / A | 7,999 | ✅ |
| R201 | honest photo at home, clean | AUTO_REFUND / A | AUTO_REFUND / A | 2,499 | ✅ |
| R202 | honest photo at home, clean | AUTO_REFUND / A | AUTO_REFUND / A | 3,299 | ✅ |
| R203 | honest photo on a white table, minor scratch | AUTO_REFUND / B | AUTO_REFUND / B | 7,199 | ✅ |
| R204 | honest kettle photo on a white table | AUTO_REFUND / A | AUTO_REFUND / A | 2,499 | ✅ |
| R300 | day 30: last day of the window | AUTO_REFUND / A | AUTO_REFUND / A | 3,299 | ✅ |
| R301 | day 31: one day late, a person decides | HUMAN_REVIEW | HUMAN_REVIEW / A | 3,299 | ✅ |
| R302 | damaged in transit but 80 days later | HUMAN_REVIEW | HUMAN_REVIEW / C | 2,499 | ✅ |
| R400 | reason in title case: full refund, no fee | AUTO_REFUND / C | AUTO_REFUND / C | 2,499 | ✅ |
| R401 | 'arrived broken' means damaged in transit: full refund, no fee | AUTO_REFUND / C | AUTO_REFUND / C | 2,499 | ✅ |
| R402 | 'not working' means defective: full refund, no fee | AUTO_REFUND / C | AUTO_REFUND / C | 2,499 | ✅ |
| R403 | 'wrong item' means wrong item sent: full refund, no fee | AUTO_REFUND / C | AUTO_REFUND / C | 2,499 | ✅ |
| R500 | clean, but INR 18,999 is above the auto-refund limit | HUMAN_REVIEW | HUMAN_REVIEW / A | 18,999 | ✅ |
| R501 | two minor marks: open-box with a 10% fee | AUTO_REFUND / B | AUTO_REFUND / B | 7,199 | ✅ |
| R502 | major damage on a change of mind: a 25% deduction needs a person | HUMAN_REVIEW | HUMAN_REVIEW / C | 5,999 | ✅ |
| R600 | front clean, second photo shows a crack | AUTO_REFUND / C | AUTO_REFUND / C | 2,499 | ✅ |
| R601 | 'defective' but nothing visible: refund after the warehouse checks | REFUND_ON_RECEIPT / A | REFUND_ON_RECEIPT / A | 2,499 | ✅ |
| R700 | photo too dark | HOLD | HOLD / - | 0 | ✅ |
| R701 | photo badly blurred, model still answers | HOLD | HOLD / - | 0 | ✅ |
| R800 | wrong product in the photo | HOLD | HOLD / - | 0 | ✅ |
| R801 | model misses a minor scratch | AUTO_REFUND / B | AUTO_REFUND / A | 7,999 | ❌ |
| R802 | model invents a scratch on a clean item | AUTO_REFUND / A | AUTO_REFUND / B | 7,199 | ❌ |

## Known misses

- R104 (catalog image cut out and pasted on a floor): got REFUND_ON_RECEIPT / A, expected HOLD
- R105 (screenshot of our product page; the model doesn't flag it): got REFUND_ON_RECEIPT / A, expected HOLD
- R801 (model misses a minor scratch): got AUTO_REFUND / A, expected AUTO_REFUND / B
- R802 (model invents a scratch on a clean item): got AUTO_REFUND / B, expected AUTO_REFUND / A
