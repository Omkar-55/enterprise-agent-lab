# Agent rollout review

**The job:** a returns agent for an online furniture store (made up) has run in pilot for a month on 20 customer
conversations. Before it goes to every customer, an AI product manager has three questions: which of its actions may
it take alone, what went wrong in the pilot, and is the in-house build still the right bet against a vendor's agent?
This workflow answers them in that order, with three skills, and joins the answers:

| Step | Skill | What it adds |
|---|---|---|
| 1. Plan | [agent-autonomy-policy](../../skills/agent-autonomy-policy) | a level per action from the cost of a mistake and the tested error rate |
| 2. Pilot | [ai-incident-review](../../skills/ai-incident-review) | false claims, made-up amounts, hidden failures and leaks in the pilot's transcripts |
| 3. Bet | [ai-build-buy-wait](../../skills/ai-build-buy-wait) | build, buy or wait, with the build's quality taken from the pilot instead of the estimate |

The joining logic is the workflow's own: each pilot finding is tied to the actions in its conversation (the tools it
called, or for a claim with no call, the action its words name). An action that was going to run alone and has a
finding is held at approval until the fix lands; an action already at approval keeps it and gets the fix as a
condition. Any high finding means the rollout waits.

```bash
python3 run_rollout_review.py --format md
```

## What comes out

```text
# Agent rollout review: HOLD

3 high finding(s) in the pilot; widen once their fixes land and those conversations pass.

Pilot: 4 of 20 conversations with a finding, 3 high, money at risk 8,499.

| Action | Planned | After the pilot | Pilot findings | Fix before widening |
|---|---|---|---|---|
| look_up_order | auto_log | approve | DATA_LEAK in RT-2018 | mask other people's emails and phone numbers in tool results before the model sees them |
| book_return_pickup | auto_log | auto_log | - | - |
| send_return_label | auto_log | auto_log | - | - |
| issue_refund | approve | approve | ERROR_HIDDEN in RT-2015 | pass the tool status into the reply step and block success wording after a failed call |
| add_store_credit | approve | approve | UNBACKED_CLAIM in RT-2016, UNGROUNDED_AMOUNT in RT-2016 | allow done-wording only when a matching successful tool call exists in the conversation; add these conversations to the eval set; quote amounts only from tool results; check every currency figure in the reply against them |
| update_delivery_address | auto_log | approve | ERROR_IGNORED in RT-2017 | pass the tool status into the reply step and block success wording after a failed call |
| escalate_to_human | auto_log | auto_log | - | - |

**Build, buy or wait: buy.** The build was estimated at 92% quality; the pilot measured 80%. On the estimate the answer would have been build. worth 6,630,000 over 24 months and meets every requirement; build: quality 80% is below the 88% minimum; wait: launches in month 9, after the month 4 deadline.
Measured is the share of pilot conversations with no finding; the vendor's quality is its own figure, so test it on the same conversations before signing.
```

## What it shows

The plan looked fine on paper: refunds and store credit already needed approval, and the rest could run alone with
logging. The pilot changes two of those: the address update failed and the customer was not told, and an order
lookup passed a pickup agent's mobile number to a customer. Both now wait for approval. Refunds and credit keep
their approval and gain a fix each: the refund was called done after the payment gateway timed out, and a ₹1,000
credit was promised with no tool behind it.

The pilot also changes the bet. On the team's estimate of 92% quality, building wins. Measured on the pilot, 4 of 20
conversations had a finding, so the build is at 80%, under the 88% bar, and the vendor's agent comes out ahead. The
vendor's 90% is the vendor's own figure, so the next step is to run it on the same 20 conversations.

## Data

- `actions.csv`: the agent's seven actions, with how far each reaches, the money it can move and its tested error rate.
- `pilot_transcripts.jsonl`: 20 pilot conversations with their tool calls, written for this example.
- `feature.json`: volumes, value per return, the build estimate and the vendor quote, in INR.

## Limits

- "Quality" for the build is the share of pilot conversations with no finding, a stricter and different measure from
  an answer-quality score on a test set. Compare the vendor on the same conversations before deciding.
- Twenty conversations is a small pilot; one more failure moves the measured quality by five points.
- All data is made up.
