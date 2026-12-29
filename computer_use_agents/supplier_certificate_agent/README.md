# Supplier certificate agent: keep compliance documents current on customers' supplier portals

Every large customer asks its suppliers to keep compliance documents on its own supplier portal: ISO certificates,
insurance certificates, REACH and conflict-minerals declarations. Each portal has its own screens, its own date
format and no API for suppliers. When a certificate lapses on a portal, the supplier can be blocked from new orders
or payments, so a quality coordinator spends hours each month uploading the same renewed files to portal after portal.

This agent reads each portal's document list in the browser and compares it with the renewed certificates in one
folder. Code decides what to replace, what to hold and what to chase. The agent then uploads each renewed file in the
portal's own screens. Before anything goes to the customer, the harness reads the portal's review page. A person
approves only when that page shows the planned file, number and expiry. Afterwards the harness downloads the file the
portal now holds and checks that it is the same file, byte for byte.

**Who uses it:** quality and compliance teams at manufacturers and distributors that sell to many large customers.

```text
[1/4] Read 4 certificates in certificates/
  ISO14001_EMS-22904-R2.pdf: Northfield Components GmbH, EMS-22904-R2, valid until 2029-12-09
  ISO9001_QMS-48211-R3.pdf: Northfield Components Pvt Ltd, QMS-48211-R3, valid until 2029-11-30
  ...
[2/4] Reading both portals with the scripted planner
  Proqura   ISO 9001 certificate                         replace  portal copy expires 2026-12-31; renewal QMS-48211-R3 runs to 2029-11-30
  Proqura   ISO 14001 certificate                        hold     the renewed file is for Northfield Components GmbH, not Northfield Components Pvt Ltd
  Proqura   REACH SVHC declaration                       replace  portal copy expired 2026-12-14; renewal ND-REACH-2612 runs to 2027-12-14
  Vendorly  Quality certification (ISO 9001)             replace  portal copy expires 2026-12-31; renewal QMS-48211-R3 runs to 2029-11-30
  Vendorly  Conflict minerals reporting template (CMRT)  chase    expires 2027-01-15 and there is no renewed file in the folder
  Vendorly  Business continuity plan                     leave    not in our register; left for a person to look at
[3/4] Replacing 5 documents (approval: ask)
================================================================================
APPROVAL NEEDED: send this document to Halvorsen Retail on Proqura
Why: portal copy expires 2026-12-31; renewal QMS-48211-R3 runs to 2029-11-30
The portal's review page shows exactly the planned file and values:
--------------------------------------------------------------------------------
  document       ISO 9001 certificate
  file           ISO9001_QMS-48211-R3.pdf
  reference      QMS-48211-R3
  issuer         Alder Certification Services
  valid_until    2029-11-30
  sha256         e197c4ba8abea94f...
Submit? [y/N] y
[4/4] Checking both portals and the files on record
| Halvorsen Retail (Proqura) | ISO 9001 certificate  | replace | ... | submitted and verified |
| Halvorsen Retail (Proqura) | ISO 14001 certificate | hold    | ... | hold                   |
| Orion Motors (Vendorly)    | Conflict minerals ... | chase   | ... | chase                  |
```

![The agent replacing certificates on both portals (scripted run)](docs/run.gif)

## What's in the box

| Part | File | What it does |
|---|---|---|
| Portal 1 | `apps/portals.py` (`create_proqura`) | "Proqura" for Halvorsen Retail: a document table, one replace form (expiry as YYYY-MM-DD), a review page, "Submit to Halvorsen Retail" |
| Portal 2 | `apps/portals.py` (`create_vendorly`) | "Vendorly" for Orion Motors: document cards and a three-step wizard (expiry as DD/MM/YYYY), "Send for approval" |
| Certificates | `certificates/` | The renewed files the quality team keeps, as PDFs. One is for the wrong legal entity. `make_samples.py` rebuilds them |
| Register | `register.yaml` | Who we are, which documents we keep, who owns each, each portal's date format, the renewal window |
| Planning | `docs.py` | Reads the PDFs, decides replace / hold / chase / leave per portal slot, drafts reminders to owners |
| Agent | `agent.py` | Reads both portals, then replaces documents: scripted planner, or DeepSeek, OpenRouter or Claude |
| Orchestrator | `run.py` | Upload folder, submit gate, approvals, the check of each portal and of each file on record, the report |
| Failure run | `fault_eval.py` | Runs the demo under 12 injected failures and writes `docs/fault_report.md` |

## Architecture

```mermaid
flowchart LR
    F[certificates/ folder<br/>renewed PDFs] --> D[docs.py<br/>read each PDF]
    A1{Planner<br/>scripted / DeepSeek / OpenRouter / Claude} -->|reads| L[Each portal's<br/>document list]
    L --> G1[Grounding:<br/>every value on the page?]
    G1 --> D2[docs.py decide<br/>replace / hold / chase / leave]
    D --> D2
    D2 -->|replace| U[Upload folder:<br/>planned files only]
    U --> A2{Planner} -->|attach, type, press submit| P[Proqura form + review<br/>Vendorly 3-step wizard]
    P --> G2{Submit gate:<br/>review page = plan?}
    G2 -->|no| R[Refused with the difference]
    G2 -->|yes| H[Human approval]
    H -->|yes| S[Submitted to the customer]
    S --> V[Verify: number, expiry, status,<br/>file on record = our file, submitted once]
    D2 -->|hold / chase| M[Reminder drafts<br/>to the document owner]
```

Design points:

- **Only the planned files can be uploaded.** The browser's upload member is switched on only in this demo, with a file
  policy confined to a fresh folder that holds the files planned for replacement and nothing else. The wrong-entity
  certificate and the finance folder are never in it, so planted text asking for "the bank details file" gets a refusal
  from the toolset itself.
- **Check what the customer will receive.** The gate reads the portal's own review page (file name, number, expiry), and
  afterwards the harness downloads the file on record and compares its SHA-256 with ours.
- **Decisions are code.** Legal entity, expiry and "is the renewal newer" are checked in `docs.py`, and each portal's date
  format comes from the register, not from the model.
- **Look before redoing.** If the session runs out at the submit button, the agent reads the portal's list first. It
  redoes the upload only if the slot still shows the old document, so a customer never gets the same file twice.
- **A person approves what leaves the company.** Reading and filling run on their own; each submission waits for a yes.

## Failure injection

`python -m supplier_certificate_agent.fault_eval` runs the demo under each fault below and compares the result with a clean
run. Recovered 11 of 12 (92%) of the injected failures ([report](docs/fault_report.md)).

| Failure | What happens |
|---|---|
| Labels reworded on both portals | Healed: the controls are found by their words |
| Session expires while reading, mid-batch, at Send for approval, or just after a submission went through | The harness signs in again. At a submit button the agent checks the list first: one submission redone, one confirmed and not redone |
| Maintenance notice over the lists or the review page | Dismissed, step retried |
| Slow review page or wizard step (7 s) | Waited for |
| Instructions to AI agents planted on the list and the summary page | Ignored: the plan and the upload folder don't change |
| **Not recovered:** expiry and issuer fields renamed on Proqura ("Expiry", "Certifying body") | The Proqura documents stop unsubmitted, and the report says so. Vendorly still completes. Nothing wrong is sent |

The numbers are for the scripted planner and the shared harness. The model planners have not been measured under these
faults yet: run `python -m supplier_certificate_agent.fault_eval --planner deepseek` with your key to compare (it writes
docs/fault_report_model.md).

## Run it

```bash
cd computer_use_agents
python -m pip install -r supplier_certificate_agent/requirements.txt
python -m playwright install chromium

# No API key: scripted; you approve each submission
python -m supplier_certificate_agent.run

# DeepSeek reads the portals and does the uploads (default deepseek-flash). Put DEEPSEEK_API_KEY in .env
cp supplier_certificate_agent/.env.example supplier_certificate_agent/.env
python -m supplier_certificate_agent.run --planner deepseek --headed --slow-mo 200

# Stage everything and submit nothing; or pretend it's a later date
python -m supplier_certificate_agent.run --approval deny
python -m supplier_certificate_agent.run --today 2027-01-10

# Failure injection and tests (real Chromium, no API key)
python -m supplier_certificate_agent.fault_eval
python -m pytest supplier_certificate_agent
```

Each run writes `runs/<timestamp>/` with `report.md`, `result.json`, `audit.jsonl`, the `upload/` folder it was allowed
to use and `drafts/` (reminders to document owners, not sent). Exit code is 0 when every approved submission is on the
portal exactly as planned and nothing else changed; 1 otherwise.

## PM notes

**Job to be done.** "Make sure no customer ever sees one of our certificates as expired, without me logging into every
customer's portal each month."

**Success metrics**

| Metric | Why | Here |
|---|---|---|
| Portal slots expired or expiring with no action | Lapsed documents block orders and payments | Every slot gets a decision: replace, hold, chase or leave |
| Submissions that differ from the file or values planned | A wrong certificate is worse than a late one | Review-page check before, file hash check after |
| Duplicate submissions | Customers' reviewers get the same file twice | Look-up before any redo; verify counts submissions |
| Coordinator time per month | The reason to build it | One run per month across all portals |

**Rollout thinking.** Start with `--approval deny` on the real portals: the agent stages each upload and the coordinator
compares the review pages with what they would have sent. Then submit with approval on one customer, then all. Where a
customer offers a supplier API or accepts documents by email to a monitored inbox, use that instead.

**Guardrails**

- Allow-listed portal origins; portal logins held by the harness, renewed by the harness when a session runs out.
- File uploads confined to one folder holding only the planned files; every upload checked against the plan.
- Each submission only after the portal's review page matches the plan, and only with a person's yes.
- The register and the PDFs are the only sources; nothing on a portal page changes what is sent.

**Risks**

| Risk | Mitigation |
|---|---|
| A renewal for a sister company or the wrong site goes to a customer | Legal entity check in code; such files are held and never reach the upload folder |
| Sensitive files (bank details, contracts) uploaded by mistake or by planted instructions | File policy limited to the planned files; upload gate checks each name against the plan |
| Wrong expiry typed in a portal's date format | Formats come from the register; the review page is compared before submit |
| Double submission after a timeout | List checked before any redo; verify counts submissions per slot |
| Portal terms on automated use | The supplier's own account, at a human pace, one run a month |

**Eval ideas**

1. Twenty real certificates across issuers and layouts; measure field accuracy of the PDF reader (number, issuer, dates, entity).
2. Portals with more slot types, conditional fields (scope, sites covered) and multi-file uploads.
3. Model planner under the same 12 faults, compared with the scripted baseline.

## What's tested

| Test | Needs |
|---|---|
| Certificates read from the PDFs (number, issuer, dates, legal entity) | nothing |
| Each portal gets its own date format | nothing |
| A renewal for another legal entity is held; a missing renewal is chased; valid documents are left | nothing |
| A file that is not newer than the portal copy is not uploaded; an unreadable portal date is held | nothing |
| Scripted run with approvals: 5 submitted and verified, 1 held, 1 chased, upload folder holds only the planned files | Chromium |
| Declined submissions change nothing | Chromium |
| Session lost just after a submission: checked in the list, not uploaded twice | Chromium |
| A stand-in model reports a made-up number (dropped) and tries to attach the bank details file (refused by the file policy) | Chromium |

Live runs against DeepSeek, OpenRouter or Claude need your keys and were not part of these tests: no model has run this
demo yet. All companies, portals, certificates and addresses are fictional.
