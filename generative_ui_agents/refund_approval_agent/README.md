# Refund approval agent (A2UI)

A support agent that **prepares** refund decisions and lets a person **make** them. It reads each ticket, looks up the order, runs the refund policy, and renders an approval card: policy checks, a recommendation with its reason, an editable decision and a drafted customer reply. The support lead presses Approve, Reject or Escalate to finance. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. No money moves and no message is sent. Orders, customers and tickets are invented.

![Approval card for a broken chair: policy checks, recommendation and decision](docs/screenshot.png)

*Approval card for a broken chair: policy checks, recommendation and decision. Captured from the running app in mock mode, without a model.*

## The problem

Refund tickets are high-volume, repetitive and risky. Fully automated refunds leak money to abuse; fully manual ones make customers wait days while agents dig through the order system, the courier portal and the policy PDF. Most teams want the middle: let the agent do the digging, keep a person on the decision, and keep an audit trail.

**Users:** support leads approving refunds (primary), finance reviewing escalations, ops managers auditing decisions.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Queue | Open tickets with customer, order, amount, issue and a Review button | One A2UI `List` with a **template**; each card's button sends its own ticket id through an item-relative path |
| Approval card | Customer's words, policy checks (pass / review / fail), order items, the recommendation and why | `Tabs` + custom `DataTable` and `StatusBadge` components |
| Decide | Resolution, amount, internal note, reply draft; Approve / Reject / Escalate | `@checks` disable Approve above the approver's ₹10,000 limit, right in the browser |
| Receipt | Audit trail (recommended vs decided, override flag, note, time) and the final customer reply | New surface; the old card is deleted so it can't be pressed twice |

Seeded scenarios cover the cases a real queue has:

| Ticket | Situation | Agent recommends |
|---|---|---|
| TCK-9101 | 3 of 12 dinner-set pieces cracked | Partial refund ₹875 |
| TCK-9102 | Courier lost the parcel | Full refund incl. shipping |
| TCK-9103 | "Thinner than shown", 33 days after delivery | Reject: outside return window |
| TCK-9104 | One of four chairs broken; customer wants all ₹18,999 back | Partial ₹4,750; a full refund is over the limit, so escalate |
| TCK-9105 | Wrong colour; customer has 3 refunds in 90 days | Replacement, with a risk flag |

## Architecture

```mermaid
flowchart LR
    T[Ticket text] --> TR{Triage}
    TR -->|mock| R[Rules]
    TR -->|LLM| L[OpenRouter / DeepSeek / others<br/>issue, pieces, wish, one empathy line]
    R & L --> P[policy.py<br/>checks + recommendation + amount]
    O[(Orders)] --> P
    P --> C[Approval card<br/>A2UI surface]
    C -->|Approve / Reject / Escalate<br/>A2UI action| S[Server re-checks:<br/>limit, order total, override note]
    S --> A[Audit trail + receipt]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What the customer is asking about | Model (or rules) | Reading messy text is what models are good at |
| Tone of the reply's first sentence | Model, filtered | Sentences with amounts, dates or promises are thrown out and replaced |
| Eligibility, amount, recommendation | `policy.py` | Auditable, testable, same answer every time |
| The final call | A person | Money and customer relationships |
| Limits and override notes | Browser (`@checks`) **and** server | The UI guides; the server never trusts the client |

## Run it

```bash
cd generative_ui_agents/refund_approval_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8103
```

Open http://localhost:8103 and click **Show the queue**. Try TCK-9104: change the resolution to Full refund and the amount to 18999, and watch Approve switch off and point you to Escalate.

### Scenario eval

```bash
python eval_triage.py              # rules, no key needed
python eval_triage.py --compare    # rules and your model side by side (key in .env)
```

Three sets: `eval/cases.jsonl` is the development set the rules are improved against; `eval/test.jsonl` is the frozen test set (the held-out set from the first round), never used to change the rules; `eval/unseen.jsonl` was written after the last rule change and run once; it was committed together with that change, so the history can't show the order. The test set was seen once before this round's changes, and the new development cases cover the same kinds of wording, so treat the test number as optimistic and the unseen number as the honest one.

Two numbers matter: how often the reader is **right**, and how often it is **wrong without anyone being asked** (the errors that would go through). When the reader isn't sure, it sends the case to a person instead of deciding.

**Fail-safe.** When the reader can't tell what went wrong, finds no order number, sees two issues at once, or can't count the damaged pieces in a set, the queue and the approval card say **✋ Check the reading** and why. With a model, a disagreement with the rules does the same. Every refund is still approved by a person; this flag makes sure they don't trust a wrong reading.

| Set | Right | Wrong and unreviewed |
|---|---|---|
| Development (14) | 14 of 14 | 0 |
| Test, frozen (8) | 7 of 8 | 1 (a piece count: "two chairs ... and one has a split seat" read as 2) |
| Unseen (6) | 0 of 6 | 0 (all six went to a person) |
| Model + checks | Not run yet | Not run yet |

The unseen set is the fail-safe working: the rules didn't know any of the six phrasings (*smashed*, *RTO*, *shed fibres*, *got a steel one*, *cancel*, *snapped*), and every one was sent to a person rather than decided as "other".

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

11 tests: the scenario eval (development set must pass, at most the one known unreviewed error on the frozen test set), the fail-safe, triage rules on every seeded ticket (including "one of the four chairs" counting as one), policy recommendations, the templated queue, approve with audit, the limit and override-note rules, the server-side order-total check, pasted tickets and stale cards, and the LLM paths with a scripted model. Two renderer tests in `../a2ui_kit/web/tests` check the list template and the Approve limit in jsdom.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Median handling time per refund ticket | Core efficiency | −50% vs manual |
| Agreement rate (approved as recommended) | Trust in the agent | 80%+; read the overrides weekly |
| Override reasons by category | Where policy or triage is wrong | Feeds policy and prompt changes |
| Refund leakage (refunds later found unjustified) | Money | Flat or lower than manual |
| Escalations to finance | Workload shift | Only above-limit or flagged cases |
| CSAT on refund tickets | Customer outcome | Up, because answers are faster |

**Risks**

| Risk | Mitigation |
|---|---|
| Approver rubber-stamps the agent | Checks table shows failures in red; overrides and agreement rate are tracked per approver |
| Model promises money in the reply | Model writes only one empathy sentence, filtered for amounts and promises; code writes the commitment |
| Approval above authority | `@checks` in the UI plus a server check; only finance can go above ₹10,000 |
| Double refunds | Card is deleted after a decision; actions from old cards are refused |
| Serial refund abuse | Refund history check flags 3+ refunds in 90 days |
| Customer data in prompts | Only the ticket text goes to the model, not payment details |

**Eval ideas**

- 300 historical tickets with the human decision as the label; measure agreement, and look at every disagreement by issue type.
- Triage accuracy per field (issue, affected pieces, wish), with tricky phrasing ("one of the four", "the whole set", sarcasm).
- Red-team the empathy line: does any model output slip a promise past the filter?
- Shadow mode for two weeks: agent recommends, humans decide as today, compare outcomes before switching the card on.

**What I'd build next:** photo evidence review with a vision model, bulk approve for low-value tickets that pass every check, and Slack approval cards using the same A2UI surface.

## Files

| File | Role |
|---|---|
| `store.py` | Orders, customers and the ticket inbox |
| `policy.py` | Return window, eligibility, refund history, approver limit, recommendation, server-side decision check |
| `triage.py` | Rule and LLM triage; strips promises from model-written text |
| `agent.py` | Queue, approval card, decisions, receipt with audit trail, reply drafting |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
