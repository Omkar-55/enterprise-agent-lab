# Roster rules and how to fix breaks

Defaults in `assets/rules.json` are common policy values. Working-time law
differs by country, state and sector (and by agreement with unions or
contractors), so set the rules to what applies before relying on the result.

| Rule | Default | Typical fix |
|---|---|---|
| Hours per day | 9 | Split the extra shift; never cover a gap with a double shift |
| Hours per week | 48 | Move a shift to someone under their hours |
| Rest between shifts | 11 h | Do not put a closing shift before an opening shift |
| Consecutive days | 6 | Give a weekly off; swap with someone off that day |
| Overlap | none allowed | Data error or a double booking: fix the roster |

## Coverage

Each coverage rule says how many people and how many with each skill must be
on site for the whole shift. A person counts only if their shift covers the
full window.

When fixing a gap, prefer, in order:
1. someone with the skill who is under their weekly hours and rested;
2. moving a skilled person from a shift with spare skilled cover;
3. approved overtime, within the daily and rest rules.

Overtime cost = overtime hours x hourly rate x the overtime multiplier.
