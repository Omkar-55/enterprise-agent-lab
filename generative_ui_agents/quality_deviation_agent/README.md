# Quality deviation agent (A2UI)

A manufacturing quality deviation, from an operator's report to a non-conformance report (NCR) that can actually close. An operator says what failed; the agent sets the severity from the control plan, finds every batch made since the last passing check (and flags the ones already shipped), plans containment, offers root causes that have caused this failure before, and plans the corrective action and its effectiveness check. The server refuses "use as is" on a safety characteristic and won't close the report until containment is done, every batch has a disposition, a root cause and corrective action exist, and the customer has been told about anything shipped. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The plant, parts, customers, batches and history are invented. Nothing is sent and no stock is moved.

![Non-conformance report for a bolt torque failure: critical, four batches at risk, one already shipped](docs/screenshot.png)

*Non-conformance report for a bolt torque failure: critical, four batches at risk, one already shipped. Captured from the running app in mock mode, without a model.*

## The problem

When a check fails on the line, the first hour decides how bad it gets. Someone has to work out which batches are suspect (everything since the last good check, not just the current one), whether any have already left the plant, and what can be done with the parts. Under pressure, a batch gets missed, safety parts get waved through "as is", or the report sits open for weeks because nobody can see what's left to do. The customer then finds the problem first.

**Users:** production supervisors and quality inspectors (primary), quality and process engineers, and the customer quality engineer.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Report | Severity, failure rate in the sample, batches at risk, open actions, and the spec and class from the control plan | `KpiTile`s |
| Batches | One card per suspect batch: quantity, production window, held in the plant or already shipped, and Rework / Sort / Scrap / Use as is | `List` **template**; each card's buttons send its own batch id |
| Root cause | Causes that produced this failure before, how often, and the usual fix; Choose plans the corrective action and effectiveness check | `List`; server plans dates from severity |
| Actions | Containment, corrective action and effectiveness check with owners and due times; Mark done | Server checks the order |
| Customer | A drafted notification for shipped batches, and Mark customer told | Nothing is sent |
| Close | Refused until every rule is met, and says what's missing | Locks the report |

## The rules (`quality.py`)

| Rule | Detail |
|---|---|
| Severity | From the characteristic's class on the control plan: safety → Critical, key → Major, standard → Minor |
| Suspect batches | Every batch of the same part on the same line that ended after the last passing check |
| Dispositions | Rework, sort or scrap always; "use as is" only with the customer's written concession, and never on a safety characteristic |
| Containment | Quarantine what's still in the plant, check the next 50 units before restarting the line, and tell the customer about anything shipped |
| Corrective action | Due in 7, 14 or 30 days by severity, followed by a 10-day effectiveness check that can't be marked done before the fix |
| Close | Every batch decided, containment done, a root cause, a corrective action, and the customer told if anything shipped |

For the example, bolt torque on a brake caliper bracket is a safety characteristic, so it's critical. The last good torque check was at 07:30, so four batches are suspect, and B-2286 already left for the customer at 09:15.

## Architecture

```mermaid
flowchart LR
    M[Operator's report] --> I{Read part, check, line, counts}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Part and check on the control plan,<br/>counts written in the report]
    R & G --> Q[quality.py<br/>severity, suspect batches,<br/>containment, causes]
    Q --> U[NCR surface<br/>batches, root cause, actions, customer, close]
    U -->|Disposition / Choose / Mark done| C[Server checks the rules]
    C --> U
    U -->|Close| V{Everything done?}
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What failed, where, how many | Model (or rules), checked | The part and check must be on the control plan; counts must be in the report |
| Severity, suspect batches | `quality.py` | From the control plan and the production log, the same every time |
| Disposition | Quality engineer | It's a judgment on parts, within the rules |
| Root cause | Process engineer | History suggests; the engineer confirms on the floor |
| Telling the customer | Customer quality engineer | The message is a draft; nothing is sent |

## Run it

```bash
cd generative_ui_agents/quality_deviation_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8120
```

Open http://localhost:8120 and click **Torque failures, line 3**. Press **Close the report** (refused, with the list), then **Use as is** on any batch (refused: safety characteristic). Sort every batch, choose a root cause, mark the two containment actions done, try closing again (the customer hasn't been told), press **Mark customer told** on the Customer tab, and close. Then try **Paint adhesion, line 2**: a minor deviation where "use as is" is allowed with a concession.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

7 tests: suspect batches from the last passing check; severity, dispositions and containment from the control plan (including telling the customer about shipped batches); the rule reader; the model reader dropping counts and parts that aren't in the report, with fallback when the model fails; the full flow from report to close with every refusal; a minor deviation allowing use as is with a concession; and missing details and stale screens.

**Not tested:** this hasn't run against a live model yet. A real build would read the control plan, production log and shipments from the plant's systems and send the customer notification through the supplier portal.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Suspect batches missed in containment | The costly failure | Zero |
| Hours from report to containment done | The first hour decides the cost | Under 2 for critical |
| Escapes found by the customer before we told them | Trust | Zero |
| Days to close an NCR, and repeat NCRs for the same cause | Whether the fix works | Down |

**Risks**

| Risk | Mitigation |
|---|---|
| The last good check is recorded wrong, so a batch is missed | The suspect window is shown on every batch card; a real build reads the inspection system |
| Safety parts released as they are | Refused in code, whatever the disposition button says |
| The history suggests a familiar cause that isn't the real one | The engineer chooses; the effectiveness check catches a wrong fix |
| An operator's report is misread | The part, check and line must be on the control plan; the header shows what was understood |

**Eval ideas**

- Replay a year of NCRs: would the suspect window have caught every batch the investigation later added?
- 100 operator reports labelled with part, check, line and counts; reader accuracy with and without a model.
- Track repeat NCRs after a corrective action from this screen against the old process.

**What I'd build next:** batch genealogy across lines (a bad component lot used on several lines), photo evidence on the report, an 8D form for customers who ask for one, and links from the corrective action to the change in the control plan.

## Files

| File | Role |
|---|---|
| `quality.py` | Parts, control plan, production log, shipments, history, severity, suspect batches, actions and close rules |
| `intake.py` | Rule and model readers for the operator's report |
| `agent.py` | NCR surface with batches, root causes, actions, customer note and close |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
