# Writing a blameless postmortem

The goal is to change systems so the same failure cannot recur, not to find
someone to blame. People acted reasonably on what they knew at the time;
the postmortem asks why the system let a reasonable action cause harm.

| Instead of | Write |
|---|---|
| "The engineer carelessly changed the pool size" | "A pool size change meant for staging was merged with the release" |
| "Human error" | The condition that made the error easy (no review step, misleading default) |
| "X failed to test" | "Release checks do not cover connection settings" |
| "Be more careful" (action) | A guard, check, alert or automation with an owner and date |

## Measures

| Measure | From | To |
|---|---|---|
| Time to detect | impact start (metric over SLO threshold) | first alert |
| Time to acknowledge | first alert | first ack |
| Time to mitigate | impact start | first mitigation (rollback, failover, flag off) |
| Customer impact | impact start | metric back under threshold for the recovery window |
| Error budget burned | minutes over threshold | budget minutes = window x (1 - SLO) |

## Good action items

Each action is specific, has a named owner and a date, and is labelled
prevent, detect or mitigate. Three good actions beat ten vague ones. If
customers noticed before monitoring did, at least one action is "detect".
