# Reading an experiment

## Order of checks

1. **Sample ratio mismatch (SRM).** If users did not split as designed
   (chi-square p < 0.001), something in assignment or logging is broken: bots
   in one arm, a redirect that drops users, a crash. Stop. No metric from that
   test can be trusted, however good it looks.
2. **Primary metric.** One metric decided before the test. With several
   treatments, p-values are Holm-corrected.
3. **Guardrails.** Metrics that must not get worse (returns, latency,
   complaints, cost per order). A guardrail fails when it is significantly
   worse by more than its limit. When its confidence interval still allows
   harm beyond the limit, say "not yet ruled out".
4. **Power.** A non-significant result from an underpowered test is "we don't
   know", not "no effect". Compare the test's minimum detectable effect with
   the lift that would matter.

## Decisions

| Decision | When |
|---|---|
| invalid | SRM |
| dont_ship | a guardrail harmed, or the primary is significantly worse |
| ship | primary significantly better, guardrails ruled out |
| ship_with_caution | primary better, but a guardrail could still be harmed |
| keep_running | not significant and the test cannot yet detect the lift that matters |
| no_effect | not significant though the test could have detected the target lift |

## Things the numbers do not tell you

- Novelty effects: a new AI feature often spikes in week 1. Look at the trend
  by day before shipping.
- Segment effects: a flat average can hide a win on mobile and a loss on
  desktop. Only split after the fact as a hypothesis for the next test.
- Peeking: checking daily and stopping at the first p < 0.05 inflates false
  positives. Decide the run length up front with `plan`.

## Writing the readout

Lead with the decision and the one number behind it, then the guardrails, then
what you would do next. Give lifts with their interval, not just the point.
