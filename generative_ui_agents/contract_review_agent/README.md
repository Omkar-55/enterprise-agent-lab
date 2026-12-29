# Contract review agent (A2UI)

A first-pass reviewer for vendor agreements on the buyer's side. It reads each clause of the vendor's contract, grades it against the company's buying playbook (green, amber or red), shows the clause text next to the playbook position and the suggested wording, and lets the reviewer decide clause by clause. The result is a negotiation pack: proposed changes in priority order, points for legal, accepted fallbacks with notes, and a draft cover note to the vendor. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only, and not legal advice. The contract, vendor and playbook are invented and simplified. Nothing is sent to anyone.

![Clause cards graded against the playbook (top of the page)](docs/screenshot.png)

*Clause cards graded against the playbook (top of the page). Captured from the running app in mock mode, without a model.*

## The problem

Most vendor contracts that procurement and business teams see are the vendor's own paper, and most of them differ from the company's positions in the same ten places: payment terms, auto-renewal, liability caps, data breach notice, governing law. Legal teams don't have time to read every one first, so either everything queues for legal, or business owners sign things they didn't notice. A playbook exists, but it's a PDF nobody checks clause by clause.

**Users:** procurement and business owners doing a first review (primary), in-house legal who take the escalations, and vendor managers who negotiate.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Review | Counts of clauses outside the playbook, at a fallback, and fine | `KpiTile` |
| Clause cards | Heading and priority, grade, what the clause says, the playbook position, suggested wording, and how it was read | One `List` **template**, a `StatusBadge` per card |
| Decide | Accept, propose the wording, or escalate to legal, plus a note per clause | `ChoicePicker` and `TextField` with **item-relative** bindings, so each card keeps its own decision |
| Build pack | Server checks the decisions against the review rules | Whole `/clauses` list sent in the action's context |
| Negotiation pack | Proposed changes (most important first), legal escalations, accepted fallbacks, and an editable cover note | New surface; badge says "Draft, not sent" |

**The playbook** (`playbook.py`):

| Clause | Green | Amber | Red |
|---|---|---|---|
| Payment | 45+ days | 30–44 days | under 30 |
| Auto-renewal notice | 30 days or less | up to 60 | more than 60 |
| Termination for convenience | 90 days or less | longer | none |
| Liability cap | 12+ months of fees | 6–11 | under 6 |
| IP indemnity | given | | missing |
| Data breach notice | 72 hours or less | up to 5 days | longer, or none |
| Confidentiality survives | 5+ years | 3–4 | under 3 |
| Governing law | India | Singapore | anything else |
| Assignment | needs consent | vendor can assign freely | |
| Service levels | 99.9% and credits not the only remedy | 99.5% | lower, or none |

Each clause also has a priority (must have, important, trade-able) that orders the negotiation pack. The example contract has six reds, two ambers and two greens.

**Review rules the server enforces:** a red clause can only be accepted by legal, so the reviewer has to escalate it; accepting an amber clause needs a short note; and you can't propose wording for a clause that has none.

**Evidence quotes for the model.** With a key, a model reads each clause and returns each value with a quote copied from the clause. The quote has to appear word for word in the clause and contain the value (for example "seven (7) days" for 168 hours). Otherwise the value is dropped and the clause is graded as if it didn't say, which usually makes it red and sends it to a person.

## Architecture

```mermaid
flowchart LR
    K[Contract clauses] --> X{Read parameters}
    X -->|mock| R[Rules]
    X -->|LLM| L[OpenRouter / DeepSeek / others<br/>value + evidence quote] --> E[Evidence check:<br/>quote in clause, value in quote]
    R & E --> G[Playbook grading<br/>green / amber / red + wording]
    G --> V[Review surface<br/>one card per clause]
    V -->|decisions| S[Server rules:<br/>red needs legal, amber needs a note]
    S --> P[Negotiation pack surface<br/>priority order, legal list, cover note]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What each clause says | Model (or rules), with evidence | Reading legal wording is the model's strength; every value is traceable |
| Grade and suggested wording | Playbook code | The company's positions, applied the same way every time |
| Accept, propose or escalate | The reviewer | Business judgement |
| Accepting anything outside the playbook | Legal | That's their call, not the agent's or the business owner's |
| Sending anything to the vendor | The reviewer, outside this tool | The cover note is a draft |

## Run it

```bash
cd generative_ui_agents/contract_review_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8112
```

Open http://localhost:8112 and click **Review the contract**. Set the liability clause to **Accept as is** and press **Build negotiation pack** (refused: only legal can accept a red clause). Change it to **Escalate to legal**, accept the assignment clause with a note, and build the pack.

Without a key, clauses are read with rules written for this contract. With a key, the model reads them and the evidence check runs; any clause the model fails on is read with the rules instead.

### Scenario eval

```bash
python eval_clauses.py              # rules, no key needed
python eval_clauses.py --compare    # rules and your model side by side (key in .env)
```

Three sets: `eval/cases.jsonl` is the development set the rules are improved against; `eval/test.jsonl` is the frozen test set (the held-out set from the first round), never used to change the rules; `eval/unseen.jsonl` was written after the last rule change and run once; it was committed together with that change, so the history can't show the order. The test set was seen once before this round's changes, and the new development cases cover the same kinds of wording, so treat the test number as optimistic and the unseen number as the honest one.

Two numbers matter: how often the reader is **right**, and how often it is **wrong without anyone being asked** (the errors that would go through). When the reader isn't sure, it sends the case to a person instead of deciding.

**Fail-safe.** When a clause clearly talks about a term (payment, renewal, liability, breach, law...) but its value can't be read, the clause is graded **unknown: a lawyer should read it**, never green. Before this, a renewal clause in wording the rules didn't know was graded "no automatic renewal found". With a model, a dropped value or a disagreement with the rules also sends the clause to a lawyer.

| Set | Right | Wrong and unreviewed |
|---|---|---|
| Development (24) | 24 of 24 | 0 |
| Test, frozen (15) | 15 of 15 | 0 |
| Unseen (6) | 0 of 6 | 2 |
| Model + checks | Not run yet | Not run yet |

The two unreviewed misses are the lesson: "terminate without cause" (the rules look for *convenience*, so it's graded as no right to end) and "extends for further periods" (no *renew*, so it's graded as no renewal). Both are wrong in the customer's favour or against it, with no one asked. Wider trigger words would catch them, but they're left as they are so the unseen number stays honest; a fresh unseen set should come with that change.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

9 tests: the scenario eval (development set must pass, no unreviewed errors on the frozen test set), the fail-safe, the rule reader on every clause, grading at each boundary, the review surface's counts and default decisions, the pack rules (red needs legal, amber needs a note) and the pack's priority order and cover note, refusing wording for a green clause, the evidence check on model output (wrong value, quote not in the clause, days to hours), and per-clause fallback when the model fails.

**Not tested:** this hasn't run against a live model yet, so how well the model reads real contracts with different wording is unmeasured. The rules only know this example contract, and the playbook is a short invented one, not real legal positions.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Contracts that reach legal | Legal workload | −40%: only reds and real questions go |
| Time from receiving vendor paper to first redline | Speed | Days to under an hour |
| Clauses misgraded (checked by legal on a sample) | Quality | Under 3% |
| Reds accepted without legal | Risk | Zero, by design |
| Vendor acceptance rate of proposed wording | Negotiation outcomes | Track per clause |

**Risks**

| Risk | Mitigation |
|---|---|
| A clause is misread and graded green | Evidence quotes; a value without matching evidence is dropped and the clause goes to a person |
| Unusual clauses the playbook doesn't cover | Graded "couldn't read" and defaulted to escalate |
| Business owners treat it as legal advice | Labelled as a draft review on every screen; reds need legal |
| Wording sent without legal seeing it | The pack is a draft; sending happens outside the tool |
| Confidential contracts in prompts | One clause at a time, no party details; on-premise models for sensitive paper |

**Eval ideas**

- 100 past vendor contracts with legal's clause-by-clause grades; precision and recall per clause and grade, with the most attention on reds graded green.
- Count how often the evidence check drops a correct value, and why (tables, cross-references, defined terms).
- Time study: first review with and without the tool, and how much legal changed afterwards.

**What I'd build next:** DOCX in and tracked changes out, definitions and cross-reference resolution, a playbook editor for legal, and the legal escalation in the same inbox pattern as the service request demo.

## Files

| File | Role |
|---|---|
| `playbook.py` | The example contract, the playbook grades and wording, clause priorities |
| `extract.py` | Rule reader and model reader with the evidence check |
| `agent.py` | Review surface with per-clause decisions, server review rules, negotiation pack |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
