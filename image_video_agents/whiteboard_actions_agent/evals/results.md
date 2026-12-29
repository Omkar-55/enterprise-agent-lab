# Whiteboard actions scenario eval

**dev: 5/9 (56%)**  
**held-out: 5/8 (62%)**  

Pass means every action has the right status, owner and due date after merging duplicates. The held-out set was written and committed with the dev set before any tuning and is never used to tune.

## dev

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| D01 | Friday is a holiday: move to Thursday | READY Priya Kumar 2026-12-24 | - | ✅ |
| D02 | owner written with an @ | READY Anil Mehta 2026-12-31 | - | ✅ |
| D03 | first name and surname initial | NEEDS_OWNER - 2027-01-08 | expected READY Priya Kumar 2027-01-08 | ❌ |
| D04 | 'EOD Fri' | CHECK_DATE Sana Qureshi - | expected READY Sana Qureshi 2026-12-24 | ❌ |
| D05 | 'next Mon' | CHECK_DATE Dev Joshi - | expected READY Dev Joshi 2026-12-28 | ❌ |
| D06 | the same action on two notes | READY Anil Mehta 2027-01-08 | - | ✅ |
| D07 | initials that fit two people | AMBIGUOUS_OWNER - 2027-01-09 | - | ✅ |
| D08 | 'ASAP' is not a date | CHECK_DATE Dev Joshi - | - | ✅ |
| D09 | two owners on one note | NEEDS_OWNER - 2026-12-30 | expected AMBIGUOUS_OWNER - 2026-12-30 | ❌ |

## held-out

| Case | Scenario | Result | Problems | |
|---|---|---|---|---|
| H01 | first name and surname initial, again | NEEDS_OWNER - 2027-01-06 | expected READY Sana Qureshi 2027-01-06 | ❌ |
| H02 | '1/8' could be 1 Aug or 8 Jan | CHECK_DATE Anil Mehta - | - | ✅ |
| H03 | a written date that is a holiday | CHECK_DATE Priya Kumar 2027-01-26 | - | ✅ |
| H04 | 'by Thu' | CHECK_DATE Sana Qureshi - | expected READY Sana Qureshi 2026-12-24 | ❌ |
| H05 | duplicate with the words reordered | READY Priya Kumar 2026-12-24 | - | ✅ |
| H06 | similar but different actions | READY Anil Mehta 2026-12-31; READY Sana Qureshi 2026-12-31 | - | ✅ |
| H07 | initials in lower case | READY Anil Mehta 2026-12-30 | - | ✅ |
| H08 | 'in 2 weeks' | CHECK_DATE Dev Joshi - | expected READY Dev Joshi 2027-01-05 | ❌ |
