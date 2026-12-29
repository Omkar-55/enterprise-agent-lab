# Bank reconciliation agent (A2UI, live updates)

A month-end bank reconciliation that runs for a while, and a screen that keeps up with it. The agent works through the statement in batches; after each batch the A2UI surface updates in place (progress, matched, exceptions, unreconciled amount, a live log), streamed over server-sent events. The controller can **pause** it, **correct a rule in plain words** ("allow up to ₹50 short as bank charges", "ACME PVT LTD is Acme Private Limited", "skip the salary lines"), watch earlier exceptions get checked again under the new rule, and **resume** from where it stopped. Every streamed update is validated by Google's `a2ui-core` before it leaves the server.

> Demo only. The account, vendors, invoices and statement are invented. Nothing is posted to any ledger; the bank-charges journal is a draft.

![Run paused after B12, a bank-charges rule just added, and the exception it cleared shown in the live log](docs/screenshot.png)

*Paused after twelve lines, just after "allow up to ₹50 short as bank charges": the live log shows B10 re-checked and matched. Captured from the running app in mock mode, without a model.*

![Start, pause, three corrections, resume, then the exceptions and the draft journal](docs/demo.gif)

## The problem

Month-end reconciliation is a long, mostly boring job with a few lines that need judgment. Tools either run in a batch and hand you a wall of exceptions at the end, or make you click through every line. Most of the exceptions come from three or four missing rules (bank charges, a payee's short name, payroll that's reconciled elsewhere). The controller knows those rules but can only add them after the run, then runs it again.

**Users:** finance controllers and accounts payable teams closing the month.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Start | One surface: status badge, four KPI tiles, Pause and Resume, tabs for Live, Exceptions, Matched, Rules and Journal | `createSurface` in the `/api/turn` reply, which also says `stream: true` |
| Running | Every batch of four lines updates progress, counts and the live log in place | Server-sent events on `GET /api/stream`; each event carries an `updateDataModel` |
| Pause | The run stops after the batch it's on | Button action on `/api/turn` while the stream is open |
| Correct | A rule is added, earlier exceptions are checked again under it, the screen updates | Message, read by rules or a model, checked against the statement |
| Resume | The run carries on from the next line under the new rules | A new stream |
| Done | Exceptions for a person (possible duplicate, unknown lines, invoices not paid yet) and a draft bank-charges journal | Final streamed event, then `{"done": true}` |

## The matching rules (`recon.py`)

| Order | Rule |
|---|---|
| 1 | Excluded by a rule you added (for example payroll, reconciled elsewhere) |
| 2 | Exact: the invoice number is in the narration and the amount is equal |
| 3 | Name: same amount within 5 days and the payee is the vendor or a known alias |
| 4 | Split: one payment equal to two open invoices of the same vendor |
| 5 | Bank charges: the bank paid less by up to the allowed amount (none until you allow it; never above ₹500) |
| 6 | A payment with the same payee, amount and day as one already matched is a possible duplicate, never matched automatically, whatever the rules |

With no corrections, 32 of 47 lines match. With the three corrections in the GIF, 41 match, 3 are excluded, and 3 are left for a person: a possible duplicate payment, a refund credit and an unknown cheque. Two invoices are open with no payment yet.

## Architecture

```mermaid
flowchart LR
    S[Start] --> T["/api/turn → createSurface, stream: true"]
    T --> E["GET /api/stream (SSE)"]
    E -->|each batch| V[a2ui-core validates] --> U[updateDataModel → screen]
    P[Pause button] -->|/api/turn| F[pause flag] --> E
    C[Correction in words] --> R{Rules or model} --> K[Checked against the statement] --> X[Re-check earlier exceptions] --> U
    Q[Resume] -->|/api/turn, stream: true| E
```

The stream is a small addition to the shared kit (`a2ui_kit/server.py` and `web/shell.js`): a turn can set `stream=True`, and the agent's `stream(session)` generator yields further turns. Any other demo can use it.

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Whether a line matches | `recon.py` | The same answer every run, with the rule shown in the log |
| What a correction means | Model (or rules), checked | The amount must be written in the message, the payee must be on the statement, the vendor must be in the ledger |
| Which rules apply | The controller | They know the bank's charges and the payroll process |
| What to do with a possible duplicate | A person | It may be money to recover from a vendor |
| Posting the journal | Finance, after review | Nothing is posted here |

## Run it

```bash
cd generative_ui_agents/bank_reconciliation_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8121
```

Open http://localhost:8121 and click **Start the reconciliation**. Press **Pause** while it runs, then click **Allow ₹50 bank charges**, **ACME PVT LTD is Acme** and **Skip salary lines**, and watch the re-checked lines in the Live tab. Press **Resume**, and when it's done open **Exceptions** and **Journal**. Run it once without corrections to compare.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

6 tests: the rules alone and with corrections, a duplicate never matched even under generous rules, the correction reader, a model unable to invent an amount, a payee or a keyword, the whole flow over HTTP (start, read the event stream, pause mid-stream, a refused correction, three corrections with re-checks, resume, the final state), and guards (no stream without a run, corrections only while paused, resume while running, stale screens).

**Not tested:** this hasn't run against a live model yet, and the stream has only run on one machine with one browser (headless Chromium). The statement is generated; a real build would read a bank statement file (CAMT.053 or MT940) and the open items from the ledger.

## Eval

```bash
python eval_matching.py            # rules, no key needed
python eval_matching.py --model    # the model reader for corrections, from your .env (matching is always code)
```

Single statement lines against small ledgers (exact, name, split, bank charges at and just past the tolerance, aliases, dates outside the window, duplicates, exclusions, refunds), plus corrections in plain words. An exception goes to a person; the number that matters is **wrong and unreviewed**: money matched to the wrong invoice with nobody looking.

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| Development (20 cases) | 20 | 9 | 0 |
| Held out, frozen (14 cases, run once) | 12 | 7 | 1 |

The development set found three gaps, now fixed: two open invoices with the same vendor and amount (it picked one silently; now it asks), a narration quoting another vendor's invoice number (it matched; now it asks), and "ignore the UPI refunds" (the keyword wasn't found). The held-out set found one wrong automatic match: a payment that two different pairs of invoices add up to was matched to the first pair. A cheque line ("leave out the cheque lines") wasn't understood and went back to the controller. Neither has been fixed, so the held-out numbers stay honest. After the first held-out run, incomplete corrections were counted as going back to the controller, because that's what the agent does.

### The shared check for words that flip the meaning

Every unreviewed miss above had the same shape: the reader found the right nouns and a verb, and missed a word that changed what was meant ("except", "what if", "don't", "will", a filter it doesn't know). [`a2ui_kit/guard.py`](../a2ui_kit/guard.py) now looks for those words before a reading is acted on, in front of both the rules and the model reader; when it finds one, nothing changes and the person is asked to say it as one plain instruction. The aim is fewer wrong changes with nobody asked, at the cost of a few more questions.

| Set | Without the check | With the check |
|---|---|---|
| Fresh round 1 (10 cases, written and pushed before the check existed) | 5 right, 4 wrong and unreviewed | 9 right, 1 |
| Fresh round 2 (8 cases, written after the check was written; pushed before the check was pushed or run; run once) | 6 right, 2 | 7 right, 1 |

Round 1 was written by the same author before the check, so it isn't blind: the check's words were chosen knowing the kinds of miss it holds. Round 2 is the honest number. On the frozen held-out set above, with the check: 12 of 14, unchanged (its one miss is in matching, not in reading words). What it costs and what it misses: "Allow ₹30 of charges for NEFT only" still becomes a rule for every line, and "Skip the bulk payments" still picks the wrong keyword, a reader bug the check can't see. Those are left as they are.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Hours to close the bank reconciliation | The real cost | Down by half |
| Exceptions left for a person at the end | Rules added during the run instead of after it | Down |
| Re-runs per month end | Each re-run is wasted time | Close to zero |
| Duplicate payments caught before the vendor statement arrives | Money recovered | Up |

**Risks**

| Risk | Mitigation |
|---|---|
| A rule added in a hurry hides real errors | Rules are listed with "added by you"; tolerance is capped at ₹500; duplicates are never matched |
| A correction applied to half a batch | Corrections are taken only while paused |
| The stream drops | The surface keeps the last state; a real build would let the browser reconnect and fetch the current state |
| The model invents a rule | Amount, payee and keyword must appear in the message and on the statement |

**Eval ideas**

- Twelve months of real statements and ledgers: share matched by the rules alone, and after the corrections controllers made.
- Seeded duplicates and near-duplicates: how many are caught, how many false alarms.
- Time a controller with and without pause-and-correct on the same month.

**What I'd build next:** bank statement import, rules saved per account for next month, a split screen for a person to match an exception by hand, and posting the journal through the ERP after approval.

## Files

| File | Role |
|---|---|
| `recon.py` | Statement and ledger data, the matching rules |
| `intake.py` | Rule and model readers for corrections, with checks |
| `eval_matching.py`, `eval/` | Matching and correction eval: development and frozen held-out sets |
| `agent.py` | The surface, the batch stream, pause, correct, resume |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
| `../a2ui_kit/server.py`, `../a2ui_kit/web/shell.js` | Shared kit, now with an optional server-sent event stream |
