---
name: workforce-roster-check
description: Checks a shift roster for a warehouse, store, plant or contact centre against working-time rules and coverage needs - hours per day and week, rest between shifts, consecutive days without a weekly off, overlapping shifts, overtime hours and cost - and checks that every shift has enough people and enough people with each required skill (forklift licence, first aid), handling shifts that cross midnight; then proposes fixes. Use when a user shares a roster, rota or shift schedule and asks whether it is compliant, where coverage is short, how much overtime it creates, or how to fix it.
license: MIT
compatibility: Needs Python 3.9+ (standard library only). Rules are configurable and are not legal advice.
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: workforce-management
---

# Workforce roster check

A roster can look full and still break the rules: a double shift that covers a
gap, a closing shift before an opening shift, a week with no day off, a night
with no first aider. The script finds these; you propose the swaps.

## Inputs

- `roster.csv`: employee_id, date, shift, start, end (HH:MM; end before start
  means the shift crosses midnight), location.
- `staff.csv`: employee_id, name, skills (separated by `;`), hourly_rate.
- `assets/rules.json`: working-time limits and coverage per location and
  shift. Ask the user which rules apply to their site and update the file.

## Steps

1. Run:
   ```bash
   python3 scripts/roster.py roster.csv --staff staff.csv --format md
   ```
2. Read [references/rules_and_fixes.md](references/rules_and_fixes.md).
3. Report coverage gaps first (safety and service), then rule breaks, then
   overtime cost. For each, propose a concrete swap: who, which shift, and why
   that person (has the skill, is under hours, is rested). Re-run the check on
   the fixed roster before handing it back.

## Rules

- Do not message staff or publish the roster; propose changes only.
- Do not use protected characteristics (gender, age, religion, health) to
  assign shifts, even if the data contains them.
- Say plainly that the limits are configured values, not a legal opinion.

## Example

`examples/` is a synthetic week (4 to 10 Jan 2027) for 14 people at one
distribution centre:

- **Coverage:** Thursday morning has no first aider and is one person short.
  Saturday evening has only one forklift driver.
- **Rule breaks:** Joseph covers Friday with a 16-hour double shift, then gets
  only 8 hours of rest before Saturday morning. Imran works all seven days
  (56 hours).
- **Overtime:** 16 hours, INR 6,240 at double pay.
