# Tokens per model step, invoice entry

`python -m invoice_entry_agent.token_budget` · a stand-in model through the real OpenAI client, no paid calls

One invoice keyed the way a cautious model works: one field per turn, a screenshot every fourth turn, a fresh
read of the page after it changes. Every model call re-sends the whole conversation, so old page outlines and
screenshots are paid for again on each later step. The cuts keep the newest three results and the newest page
outline whole, cut older results to their first line, keep only the newest screenshot (and drop it once the
model has taken two more turns) and cap a single result
at 6,000 characters.

| | Every result kept | With the cuts |
|---|---|---|
| Model calls | 22 | 22 |
| Invoice posted with the right total | yes | yes |
| Tokens sent, whole run | 109,179 | 68,882 |
| Tokens per call, average | 4,963 | 3,131 |
| Tokens in the last call | 8,071 | 3,212 |
| Input cost at DeepSeek Flash's list price | $0.0328 | $0.0207 |

The cuts send 37% fewer input tokens on this run. Token counts are the planner's own estimate (about 4
characters a token, plus an assumed 1,100 tokens a screenshot); the provider's count is what is billed.
The stand-in finds the same buttons either way, which shows that the refs it needs survive the cuts. It says
nothing about whether a real model reasons as well with a shorter history; the first live run checks that.

<details><summary>Tokens sent at each call</summary>

| Call | Every result kept | With the cuts |
|---|---|---|
| 1 | 1,628 | 1,628 |
| 2 | 2,183 | 2,183 |
| 3 | 2,240 | 2,240 |
| 4 | 2,294 | 2,294 |
| 5 | 2,347 | 2,347 |
| 6 | 3,542 | 3,542 |
| 7 | 3,614 | 3,614 |
| 8 | 3,664 | 2,566 |
| 9 | 3,718 | 2,620 |
| 10 | 4,921 | 3,823 |
| 11 | 4,972 | 3,874 |
| 12 | 5,025 | 2,829 |
| 13 | 5,086 | 2,890 |
| 14 | 6,277 | 4,081 |
| 15 | 6,330 | 4,134 |
| 16 | 6,383 | 3,089 |
| 17 | 6,436 | 3,142 |
| 18 | 6,473 | 3,179 |
| 19 | 7,946 | 4,185 |
| 20 | 7,978 | 4,218 |
| 21 | 8,051 | 3,192 |
| 22 | 8,071 | 3,212 |

</details>
