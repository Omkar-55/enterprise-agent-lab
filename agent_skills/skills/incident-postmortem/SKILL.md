---
name: incident-postmortem
description: Builds an incident postmortem from raw evidence - merges alerts, pager, deploy and chat events with mixed time zones into one timeline, finds impact start and recovery from the metric against the SLO threshold, computes time to detect, acknowledge and mitigate, customer impact and error-budget burn, surfaces changes made just before impact, and lists detection and response gaps; then drafts a blameless postmortem and lints it for required sections, blaming language and action items without owners or dates. Use when a user shares incident logs, alert or chat exports, or a postmortem draft and asks for a timeline, RCA, incident report, MTTD or MTTR, or a review of a postmortem. For an AI assistant or agent that told customers wrong things, use ai-incident-review.
license: MIT
compatibility: Needs Python 3.9+ (standard library only).
metadata:
  author: enterprise-agent-lab
  version: "0.1"
  domain: site-reliability
---

# Incident postmortem

Postmortems go wrong in two ways: the timeline is reconstructed from memory
(and time zones), and the write-up blames a person instead of fixing a system.
The script fixes the first; the template and lint keep the second honest.

## Inputs

- `events.csv`: timestamp (ISO 8601 with Z or an offset), source, type
  (deploy, config, feature_flag, alert, report, ack, note, decision,
  mitigation, resolved), actor, text.
- A metric CSV: timestamp and the SLO metric (e.g. `error_rate_pct`).
- `assets/slo.json`: metric, threshold, recovery window, SLO, targets and the
  zone to display times in. Use the service's real SLO if the user has one.

## Steps

1. Build the timeline:
   ```bash
   python3 scripts/timeline.py timeline events.csv --metric error_rate.csv --format md
   ```
2. Draft the postmortem from [assets/postmortem_template.md](assets/postmortem_template.md)
   following [references/blameless_guide.md](references/blameless_guide.md).
   Use the script's measures and timeline as they are; root cause comes from
   the evidence (notes, the suspected change), and anything you infer is
   marked as such.
3. Lint the draft and fix every high issue:
   ```bash
   python3 scripts/timeline.py lint postmortem.md
   ```
   Action items need a named owner and a date; ask the user for owners
   rather than inventing them.
4. Share the draft, the lint result, and the open questions for the review
   meeting.

## Rules

- No names in cause statements; names appear only as action owners.
- Do not guess customer impact numbers; take them from the user or the data.
- The suspected trigger is a lead, not a conclusion, until someone confirms it.

## Example

`examples/` is a synthetic payments-api incident with events in UTC and IST:

- **Timeline:** a release at 14:01 IST shrank a connection pool, impact began
  at 14:06, customers reported it at 14:12, the alert fired at 14:17 (11.5
  minutes to detect, target 5), and the rollback at 14:42 ended 44 minutes of
  impact.
- **Error budget:** the incident used 102% of the month's budget.
- **Lint:** `postmortem_good.md` scores 100. `postmortem_weak.md` scores 0: it
  blames "human error", is missing sections, and its actions read "be more
  careful", owner "Team", due "soon".
