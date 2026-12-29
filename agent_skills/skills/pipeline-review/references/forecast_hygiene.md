# Forecast hygiene rules

| Flag | Why it matters | Question for the rep |
|---|---|---|
| CLOSE_DATE_PASSED (high) | The forecast counts a deal that already missed its date | "What is the real close date, and what changed?" |
| EARLY_COMMIT (high) | Commit before negotiation is hope, not a call | "What has the buyer agreed to in writing?" |
| STALE (high in commit) | No contact for 2+ weeks on a committed deal | "When did you last speak to the economic buyer?" |
| PUSHED (2+ times) | Each slip lowers the odds of closing | "What has to happen for it not to slip again?" |
| STUCK_IN_STAGE | Time in stage beyond the benchmark | "What is blocking the next stage?" |
| NO_NEXT_STEP | Nobody owns the next action | "What is the next meeting, with whom, when?" |
| BIG_DEAL | One deal can make or break the quarter | Inspect with the manager; plan B if it slips |
| NO_AMOUNT | Pipeline without value hides the real gap | Add an estimate or close it out |

## Reading the rollup

- **Call** = closed won + commit. **Risk-adjusted call** removes commit deals
  with a high flag. The gap between the two is what the forecast call should
  argue about.
- **Coverage** = open in-quarter pipeline / remaining gap to quota. Early in a
  quarter, 3x is healthy; in the last two weeks only commit and late-stage
  best case matter.
- **Weighted pipeline** uses the stage probabilities in `assets/stages.json`,
  a rule of thumb, not a prediction. Replace them with the team's historical
  win rates by stage when available.
