# Fraud case review agent (A2UI)

A review desk for a bank's fraud operations team. Transaction alerts arrive in a queue ranked by risk; each case opens as a card with the customer's usual behaviour, the timeline, and a score from a points scorecard where every point has a reason. The analyst decides: release, hold and contact the customer, block, or escalate for a suspicious activity report. The server enforces the bank's rules, including a four-eyes rule for releasing high-risk cases, and the queue updates in place. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The bank, customers and transactions are invented. No card, account or payment is touched and no report is filed.

![Case FA-7101 with its risk score, recommendation and the rules that fired](docs/screenshot.png)

*Case FA-7101 with its risk score, recommendation and the rules that fired. Captured from the running app in mock mode, without a model.*

## The problem

Fraud analysts work through hundreds of alerts a day, most of them false positives, from a screen of raw transactions and an opaque score. They can't tell the customer, their supervisor or an auditor why a card was blocked, release decisions on risky cases depend on one person, and report narratives for suspicious accounts are written by hand from scratch.

**Users:** fraud and transaction-monitoring analysts (primary), team leads who second-review releases, and compliance officers who file reports.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Queue | Alerts ranked by score with the top reasons and a status | `List` **template**; one Review button per card |
| Case | Customer profile, score (0 to 100), the scorecard's recommendation | `KpiTile`, `StatusBadge` |
| Timeline / Why this score | Each event with amounts and counterparties; each rule that fired and its points | `DataTable`s |
| Decide | Action chips, block reason, a note for the case file, a second reviewer | `ChoicePicker`, `TextField`, server checks |
| After a decision | Case card removed, queue updated in place; a report draft for mule patterns | `deleteSurface`, `updateDataModel`, new surface |

**The scorecard** (`fraud.py`) is a list of rules with points, kept in one place so risk teams can tune and audit it:

| Rule | Points |
|---|---|
| ₹1 test charges right before a big one (card testing) | +40 |
| Money sent on within minutes of arriving | +25 |
| Login from a foreign IP; many small credits from different senders | +20 each |
| New device; several payments within minutes; much larger than usual | +15 each |
| New account (under 90 days); first payment to a beneficiary | +10 each |
| Between midnight and 5 AM | +5 |
| Customer confirmed the payment on a recorded call | −35 |

70 or more is High (recommend block), 40 to 69 Medium (hold and contact), below 40 Low (release). A pass-through pattern (10+ small credits then money sent on) is recommended for a suspicious activity report whatever the score.

**Decision rules the server enforces:** a block needs a reason; releasing a High-risk case needs a second reviewer's name; going against the scorecard needs a note of at least 15 characters; a report needs the pass-through pattern; a decided case can't be reopened from the queue.

**The report narrative.** Rules write a plain factual narrative from the case. With a key, a model can write a more readable one, but every number in it must appear in the case facts and it must name the customer; otherwise the rule narrative is used. The draft goes to the compliance officer and nothing is filed from here.

## Architecture

```mermaid
flowchart LR
    A[Transaction alerts] --> S[Scorecard<br/>rules + points + reasons]
    S --> Q[Queue surface<br/>ranked, top reasons]
    Q -->|Review| C[Case surface<br/>timeline, why this score, decide]
    C -->|Submit decision| R[Server rules: block reason,<br/>four-eyes, note to override, SAR pattern]
    R -->|updateDataModel| Q
    R -->|mule pattern| N{Narrative}
    N -->|mock| RN[Rule narrative]
    N -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Every number must be<br/>in the case facts]
    RN & G --> SAR[Report draft surface<br/>for the compliance officer]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Risk score and recommendation | Scorecard code | Explainable to customers, supervisors and auditors |
| The action on the case | The analyst | It affects a real customer's money |
| Releasing a High-risk case | Two people | Four-eyes control |
| The report narrative's wording | Model, grounded, or rules | Readable writing helps; invented amounts can't be allowed |
| Filing the report | The compliance officer | A legal duty, outside this tool |

## Run it

```bash
cd generative_ui_agents/fraud_case_review_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8116
```

Open http://localhost:8116 and click **Show the alert queue**. Review FA-7101 and try to release it without a second reviewer, then block it with a reason and watch the queue update. Review FA-7103 (the mule pattern) and escalate it to see the report draft.

### Scenario eval

```bash
python eval_scorecard.py
```

Three sets: `eval/cases.jsonl` is the development set the rules are improved against; `eval/test.jsonl` is the frozen test set (the held-out set from the first round), never used to change the rules; `eval/unseen.jsonl` was written after the last rule change and run once; it was committed together with that change, so the history can't show the order. The test set was seen once before this round's changes, and the new development cases cover the same kinds of wording, so treat the test number as optimistic and the unseen number as the honest one.

Two numbers matter: how often the reader is **right**, and how often it is **wrong without anyone being asked** (the errors that would go through). When the reader isn't sure, it sends the case to a person instead of deciding.

**Fail-safe.** A case is marked **needs a second look** when its score is within 10 points of a band line, when a strong signal (card testing, money passed straight through, many small credits, a new device with a foreign IP) sits under a release recommendation, or when it carries facts the scorecard doesn't know. Releasing such a case needs a second reviewer's name, like a High case. The scorecard was also tuned on the development set: card testing now blocks on its own, and two combinations were added (new device with foreign IP; a large payment at night).

| Set | Right | Wrong and unreviewed |
|---|---|---|
| Development (13) | 13 of 13 | 0 |
| Test, frozen (10) | 10 of 10 | 0 |
| Unseen (6) | 2 of 6 | 3 |

The unseen set says the scorecard is still too lenient on low scores with several weak signals: a new device with three quick payments, a foreign IP at night, and a first payment eight times usual all come out as Low and release, and none is close enough to a band line to trigger the second look. That's a finding for the risk team; changing the rule now would need a fresh unseen set to check it.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

8 tests: the scenario eval (development set must pass, no unreviewed errors on the frozen test set), the fail-safe, scorecard scores and recommendations (including the customer confirmation pulling a score to zero), the decision rules (four-eyes, block reason, report pattern), the queue and case flow with in-place queue updates, the report draft for the mule case, refusing to reopen a decided case, and the narrative grounding check with a scripted model.

**Not tested:** this hasn't run against a live model yet, so report narratives written by a model are unmeasured. The scorecard weights are invented and untuned; a real team calibrates them on labelled fraud and false-positive history.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Alerts handled per analyst hour | Productivity | +30% |
| False-positive blocks (customers blocked who weren't defrauded) | Customer harm | Down, measured by complaints and reversals |
| Fraud losses on released cases | Risk | Flat or down |
| Time to a filed report for mule accounts | Compliance | Hours, not days |
| Decisions against the scorecard, by reason | Scorecard tuning | Read weekly |

**Risks**

| Risk | Mitigation |
|---|---|
| One analyst releases a high-risk case alone | Four-eyes rule on the server |
| A block nobody can explain | Every point has a reason on the card; a block needs a reason code |
| A report with an invented figure | Numbers in the narrative must match the case facts |
| Scorecard drift as fraud changes | Weights in one table with tests; review decisions against it |
| Customer data in prompts | Only the report narrative uses a model, with the case facts; production would use an approved, private model |

**Eval ideas**

- Backtest the scorecard on labelled history: precision and recall by band, and the cost of each false positive.
- Compliance officers rate model narratives against rule ones for clarity and accuracy.
- Shadow mode: analysts decide as today while the card shows its recommendation, to see where they disagree.

**What I'd build next:** a customer call script for holds, linked cases (shared devices and beneficiaries), and scorecard tuning from decisions.

## Files

| File | Role |
|---|---|
| `fraud.py` | Alerts, scorecard rules, bands, recommendations, decision rules, case facts |
| `narrative.py` | Rule narrative, model narrative with the grounding check |
| `agent.py` | Queue, case card, decisions, report draft |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
