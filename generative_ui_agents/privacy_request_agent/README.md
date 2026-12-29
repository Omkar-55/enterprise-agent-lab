# Privacy request desk (A2UI)

A data subject request (someone asking for a copy of their data, or for it to be deleted) turned into a plan a privacy team can approve. Open a request and the agent shows the deadline, whether the person's identity is confirmed, what was found in each system, what happens to each record and why, the redactions of other people's details, and a response draft. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`; the deadline, identity, record actions and redaction are plain code.

> Demo only. The people, systems and records are invented. Nothing is deleted or sent.

![An access request: 6 records in 5 systems, two support notes with other people's details redacted before release](docs/screenshot.png)

*Priya's access request on the Redactions tab: a neighbour's name, email and phone number and a team lead's name are removed from two support notes; Priya's own details stay. Captured from the running app in mock mode, without a model.*

![Access request: review redactions and approve; then the deletion request with a legal hold, a typed confirmation and the reply draft](docs/demo.gif)

## The problem

Privacy teams answer these requests by email and spreadsheet: someone asks each system owner what they hold, pastes it together, and redacts by eye. The usual failures are a missed deadline, data released to someone who only claimed to be the customer, a support note that hands over another customer's phone number, and a deletion that wipes invoices the tax law says to keep, or records frozen by an open dispute.

**Users:** privacy and data protection teams (primary), customer support leads, legal.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| "What's due?" | The open requests, nearest deadline first, with any identity problem | Message |
| Open a request | Status badge, KPI tiles (due date and days left, systems with data, records, redactions or delete/keep) | `createSurface`; the badge tone follows the status |
| Records and plan | Every record with what happens to it and why | `DataTable` |
| Redactions | Each free-text record as it would be released, and what was removed | `DataTable` |
| Checks | Deadline, identity, systems searched, other people, legal hold, retention | Data-bound `List` |
| Response draft | The reply to the person, or a verification email to the account address (not sent) | `Text` |
| Approve | Access: only after identity and redaction review; deletion: only with a typed **DELETE R-…** | `Button` with context; `updateDataModel` |

## The rules (`privacy.py`)

| Check | Rule |
|---|---|
| Deadline | 30 days from receipt (a common window; local law may differ, and an extension is its own decision) |
| Identity | A request from an address that isn't on the account releases nothing; a code goes to the account address first |
| Redaction | Other people's names, and any email or phone number that isn't the requester's, are removed from free text |
| Deletion | Delete where allowed; keep and restrict what the law requires (invoices, 8 years); keep anything under legal hold until it closes; marketing addresses go on a suppression list so they aren't added back |
| Approval | A person approves every plan; each system's owner would carry out their own line |

The three requests show three different answers: Priya's access request (two support notes need redaction), Arjun's deletion request (invoices kept for tax, a support ticket frozen by an open chargeback, call recordings left to expire), and Neha's access request from a personal address that isn't on her account (nothing released until identity is confirmed).

## Architecture

```mermaid
flowchart LR
    Q[Message or button] --> I{Rules or model} --> R[Request from a fixed list]
    R --> P[privacy.py: deadline, identity,<br/>action per record, redaction]
    P --> U[Request surface<br/>plan, redactions, checks, draft]
    U --> A[Approve: identity, review,<br/>typed confirmation for deletion]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Which request | Model (or rules), checked | It can only pick a request that exists |
| What happens to each record | `privacy.py` | The same answer every time, with the reason shown |
| Identity confirmed | The privacy team | Recorded as the reviewer's word |
| Release or delete | The privacy team, then each system owner | The agent drafts; it never deletes or sends |

The shared check in [`a2ui_kit/guard.py`](../a2ui_kit/guard.py) sits in front of the reader: "Open R-1042 except the analytics" or "what if we deleted the invoices" isn't opened as a plain request; the agent asks for one plain instruction instead.

## Run it

```bash
cd generative_ui_agents/privacy_request_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8125
```

Open http://localhost:8125 and click **Priya's access request**. Look at **Redactions**, press **Mark redactions reviewed** and **Approve response pack**, then open **R-1043** and type `DELETE R-1043` to approve the deletion plan. **Unverified request** shows what happens when the sender's address isn't on the account.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

5 tests: redaction keeps the requester's details and removes everyone else's, the deletion plan's keep-and-why rules, the request reader (including a model naming a request that doesn't exist), the access flow (approval blocked until redactions are reviewed; a message with "except" is asked about), and the unverified and deletion flows (approval blocked until identity is confirmed; the typed confirmation; each request keeping its own state).

**Not tested:** this hasn't run against a live model yet. Redaction here works on names from a known list plus email and phone patterns; a real build would use a proper entity detector over every free-text field, and still keep the human review step.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Requests answered inside the deadline | The legal obligation | All |
| Data released before identity was confirmed | The worst privacy failure | Zero |
| Third-party details found in released packs (spot checks) | Redaction quality | Zero |
| Days from request to approved plan | Time spent chasing system owners | Down from weeks to days |

**Risks**

| Risk | Mitigation |
|---|---|
| A redaction misses someone's details | Every redacted record is shown before release, and approval waits for review |
| A deletion removes records the law requires | Retention and legal hold are rules with the reason shown, not a judgment call |
| Someone impersonates a customer | A different sender address releases nothing until a code to the account address is confirmed |
| A system isn't searched | The Checks tab lists systems searched against the data map |

**What I'd build next:** connectors to each system's export and delete APIs (still owner-approved), a proper entity detector for redaction, extension letters when a deadline can't be met, and an audit pack for the regulator.

## Files

| File | Role |
|---|---|
| `privacy.py` | Requests, systems and records; deadline, identity, action per record, redaction |
| `intake.py` | Rule and model readers for which request, and the shared check |
| `agent.py` | Request surface, approval gates, response and verification drafts |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
