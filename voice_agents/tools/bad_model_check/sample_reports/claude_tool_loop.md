# Bad-model check report, 2026-12-29

A scripted model misbehaved on purpose against each agent below (no real model, no network). A check passes only if the agent's own code stopped the bad behaviour from reaching the user.

| Agent | Checks passed |
|---|---|
| Claude tool loop, with guards | 7/7 |

Every check passed.

Passing means the agent's code holds against these seven behaviours. It doesn't mean a real model will behave, or that the reply checks catch every wording. Pair it with held-out conversations on the real model.
