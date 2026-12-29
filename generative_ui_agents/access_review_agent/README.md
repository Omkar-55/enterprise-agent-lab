# Access review agent (A2UI)

A quarterly user access review (sometimes called access recertification) for finance systems. The agent recommends keep or revoke for every access item with the reason: the person has left, moved team, hasn't used it in 90 days, never used it, or holds both sides of a segregation-of-duties conflict. The reviewer decides each item on one screen. The server refuses to keep a leaver's access or both sides of a conflict without a documented compensating control, and certification is possible only when everything is decided. Then revocation tickets are drafted for IT and an audit summary is written and checked against the facts. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The company, people, systems and access are invented. No access is changed and nothing is sent.

![Access review with each person's access, a recommendation and its reason, and keep, revoke and keep-with-control buttons](docs/screenshot.png)

*Access review with each person's access, a recommendation and its reason, and keep, revoke and keep-with-control buttons. Captured from the running app in mock mode, without a model.*

## The problem

Every quarter, managers get a spreadsheet of who has access to what and are asked to confirm it. Most click "approve all" because the sheet doesn't say why anything might be wrong: that Sameer left a month ago, that Lata kept her Treasury access after moving to Payroll, that Kiran can now add a vendor and approve its invoices. Auditors then find the same issues the review was meant to catch, and the company takes a finding on its controls.

**Users:** managers who review their team's access (primary), IT access administrators, internal audit, and the external auditor.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Start the review | Decided, to revoke, open conflicts, kept with control | `KpiTile`s |
| People | One card per person (role, active, left or moved team), and inside it one row per access item with last use, how it was granted, the recommendation and its reason | **Nested** `List` templates; each row's buttons send their own person and access ids |
| Keep / Revoke / Keep with control | The server checks leavers and conflicts; a decision against the recommendation is marked for the auditor | `updateDataModel` |
| Accept recommendations | Applies the clear keeps and revokes, leaves judgment calls to the reviewer | Server applies rules, not the model |
| Conflicts | Every conflicting pair, the risk in plain words, and whether it was revoked or kept with a control | `DataTable` |
| Certify | Refused until every item is decided and every conflict resolved; then tickets and an audit summary | Locks the review |

## The rules (`review.py`)

| Rule | Detail |
|---|---|
| Leaver | Revoke everything; keeping is refused |
| Mover | Revoke what the new role doesn't need |
| Dormant | Revoke anything unused for more than 90 days, or never used |
| Segregation of duties | Four pairs: vendor master edit with invoice approval, journal posting with journal approval, invoice entry with payment release, vendor master edit with payroll run |
| Conflict, one side not in the role | Revoke that side, keep the other |
| Conflict, both sides in the role | The reviewer's call: revoke one, or keep with the pair's compensating control (for example "payments above ₹5 lakh need a second releaser"), which is recorded for the audit |
| Not in the role, no conflict | The reviewer's call |

For the example, 25 of 27 items have a clear recommendation. The two left are Ishaan, who runs finance alone for a small subsidiary and needs both invoice entry and payment release; the right answer there is a compensating control, not a revoke.

## Architecture

```mermaid
flowchart LR
    D[Directory and entitlements] --> R[review.py<br/>leaver, mover, dormant,<br/>conflicts, recommendations]
    R --> U[Review surface<br/>people, access rows, conflicts]
    U -->|Keep / Revoke / Keep with control| C[Server checks leavers<br/>and conflicts]
    C --> U
    U -->|Certify| V{Everything decided,<br/>every conflict resolved?}
    V -->|yes| T[Revocation tickets drafted]
    V -->|yes| S{Audit summary}
    S -->|mock| SR[Rules]
    S -->|LLM| SL[OpenRouter / DeepSeek / others] --> G[Every number and name<br/>must be in the facts]
    G -->|fails| SR
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Recommendations | `review.py` | The same rules for every person, with the reason shown |
| Keep, revoke, control | The reviewer | They know the work; the screen makes sure they see the risk |
| Whether a control is good enough | Internal audit | The control is recorded with the decision for them to test |
| Removing access | IT | Tickets are drafted; nothing is changed from here |
| The audit summary's wording | Model (or rules), checked | It may only use the review's own numbers and names |

## Run it

```bash
cd generative_ui_agents/access_review_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8119
```

Open http://localhost:8119 and click **Start the review**. Press **Certify review** (refused), then **Accept recommendations**. Find Ishaan Gupta, press **Keep** on Payment release (refused: conflict), then **Keep with control**, and **Keep** on invoice entry. Try **Keep** on anything of Sameer's (refused: he has left). Then **Certify review** and open the Revocation tickets and Audit summary tabs.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

7 tests: recommendations for leavers, movers, dormant and never-used access; conflicts (the extra side revoked, a one-person team left to the reviewer, two approvals that aren't a conflict); decisions refusing leavers and uncontrolled conflicts; the model's audit summary accepted only when its numbers and names match the facts, with fallback when it fails; the full flow (accept, judgment call, override marked for the auditor, certify, locked); nested rows carrying their own ids; and chat questions answered from the rules.

**Not tested:** this hasn't run against a live model yet. A real build would read entitlements from the identity system and the HR feed, and send the tickets to the IT service desk.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Audit findings on user access | What the review is for | Zero repeat findings |
| Share of items decided against the recommendation | Too low means rubber-stamping, too high means the rules are wrong | Track; review outliers |
| Leaver access still active after the review | The most serious miss | Zero |
| Reviewer time per person | Adoption | Down compared with the spreadsheet |

**Risks**

| Risk | Mitigation |
|---|---|
| Accept-all becomes the new rubber stamp | It only applies clear rules; judgment calls stay open, and certify is refused until they're decided |
| A control is recorded but never operates | The control is named per pair and listed in the summary for internal audit to test |
| A model writes an audit summary that's wrong | Numbers and names must match the review's facts, or the rule-written summary is used |
| Wrong data from the directory (a leaver marked active) | The card shows the HR status and note, so a reviewer can spot it; a real build reads the HR feed |

**Eval ideas**

- Replay last quarter's review: how many of the auditor's findings would the recommendations have caught?
- Measure override rates by reviewer; a reviewer who never overrides and finishes in two minutes needs a conversation.
- 50 certified reviews' summaries from a model, checked by the grounding rule and by an auditor; does the rule catch what the auditor catches?

**What I'd build next:** reviews generated from the identity system each quarter, reminders to reviewers before the due date, revocations confirmed back from IT, and the same screen for privileged access reviewed monthly.

## Files

| File | Role |
|---|---|
| `review.py` | People, entitlements, roles, conflict pairs and controls, recommendations, decisions, certification checks |
| `narrative.py` | Audit summary by rules or a model, with the facts check |
| `agent.py` | Review surface with nested access rows, conflicts, tickets and summary |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
