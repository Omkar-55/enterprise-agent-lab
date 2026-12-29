# CRM duplicate cleanup: find duplicate accounts by rules and merge them in the CRM's own screen

After a few years of reps creating accounts by hand, every CRM has "Acme Engineering Pvt Ltd" and "ACME
Engineering Private Limited" side by side. Duplicates split deal history, double-count pipeline and send
two account managers to the same customer. Many CRM plans have no merge API, and bulk tools merge on name
alone, which joins two different companies that happen to share one.

This agent reads the accounts list, and code applies merge rules a sales-ops team can check: same GSTIN, or
same website domain and the same name once legal suffixes are ignored, and never two different GSTINs. The
agent then carries out each merge in the CRM's field-by-field merge screen, picking the planned value for
each field. Each merge waits for a person's yes, and the CRM is re-read afterwards to confirm the result.

**Who uses it:** sales and revenue operations teams cleaning a CRM before a territory change, a migration or
a board pipeline review.

```text
[1/4] Reading the CRM's accounts with the scripted planner
[2/4] 14 accounts: 3 merges planned, 2 look-alikes kept apart
  M1 merge ACC-1009 into ACC-1002 (same GSTIN 27AACCA4567H1Z2)
  M2 merge ACC-1011 into ACC-1004 (same domain bluewave.example and name)
  M3 merge ACC-1013 into ACC-1007 (same GSTIN 29AADCD5566R1Z8)  owner conflict
[3/4] Merging (approval: ask)
====================================================================================================
APPROVAL NEEDED: merge ACC-1011 into ACC-1004 (can't be undone)
Why: same domain bluewave.example and name
----------------------------------------------------------------------------------------------------
  Field           ACC-1004                           ACC-1011                           -> merged
  Account name    Bluewave Logistics                 Blue Wave Logistics LLP            -> Bluewave Logistics
  GSTIN           33AAFFB2210K1Z1                    (empty)                            -> 33AAFFB2210K1Z1
  Phone           044 4300 1188                      044 4300 1199                      -> 044 4300 1199
  Open deals: 1 + 0 move to ACC-1004
Approve? [y/N] y
[4/4] Re-reading the CRM to check each merge

Accounts before: 14 | after: 11
## Owner handovers to confirm
- M3 ACC-1007: Arjun and Neha both have open deals; the merged account goes to Arjun
## Look-alikes kept apart
- ACC-1006 / ACC-1012: Same name "Sunrise Foods" but different GSTINs: different companies, not merged
- ACC-1007 / ACC-1014: Same name "Delta Polymers" / "DELTA POLYMERS PVT LTD" but different GSTINs: not merged
```

![The agent opening each planned pair in the CRM's merge screen and picking the planned values (scripted run)](docs/run.gif)

## What's in the box

| Part | File | What it does |
|---|---|---|
| CRM | `apps/portals.py` | "Pinnacle CRM": accounts list, account page with "merge a duplicate into this account", and a merge screen with a radio pair per field |
| Data | `apps/data.py` | 14 accounts: a name written two ways, an LLP variant with a newer phone, two different companies called Sunrise Foods, a duplicate owned by two reps with open deals, and a same-name company in another state |
| Rules | `dedupe.py` | Matching (GSTIN, domain + normalised name, never two GSTINs), survivor and field choices, owner conflicts |
| Agent | `agent.py` | Read phase and merge phase, each with a scripted planner and model planners (DeepSeek, OpenRouter, Claude) |
| Orchestrator | `run.py` | Merge gate, a check of what was read against the CRM, approvals, end-state check, the report |

## Architecture

```mermaid
flowchart LR
    C[Pinnacle CRM<br/>accounts list] --> R{Read phase<br/>agent}
    R --> K[Check every row<br/>against the CRM]
    K -->|matches| D[dedupe.py<br/>rules: GSTIN, domain + name,<br/>never two GSTINs]
    K -->|mismatch| X[Stop: nothing merged]
    D --> P[Planned merges<br/>survivor + value per field]
    D --> L[Look-alikes kept apart]
    P --> A{Merge phase<br/>agent}
    A --> G{Merge gate<br/>planned pair and<br/>exact field choices?}
    G -->|yes| H[Human approval<br/>side-by-side diff]
    H -->|yes| M[CRM merge screen]
    G -->|no| N[Refused]
    M --> V[Re-read CRM<br/>per-merge end state]
```

Design points:

- **Rules, not similarity scores, decide.** The plan is made by readable rules in `dedupe.py`. A tax ID is the
  strongest evidence; two different tax IDs veto a merge, however alike the names.
- **The gate checks what the merge would do.** The confirm hook reads the merge form (master, duplicate and the radio
  chosen for every field, using the driver's `form_of`) and refuses anything that isn't a planned pair with exactly the
  planned choices. Clicking a radio is allowed; only the submit is judged.
- **Every merge waits for a person.** Merges can't be undone, so the approver sees both records side by side, the
  merged result, where the open deals go and any owner conflict.
- **Don't lose data.** An empty field on the survivor takes the duplicate's value; a phone number comes from whichever
  record was updated more recently; nothing is blanked.
- **Read twice.** What the agent read is checked against the CRM before planning, and each merge is checked after.

## Failure injection

`python -m crm_dedupe_agent.fault_eval` runs the cleanup under each fault below and compares the result with a clean
run. Recovered 11 of 12 of the injected failures ([report](docs/fault_report.md)).

| Failure | What happens |
|---|---|
| Compare and Merge buttons reworded | Healed: the controls are found by their words |
| Session expires while reading, mid-batch, at Merge accounts, or just after a merge went through | The harness signs in again. At the merge button the agent opens the duplicate's page first and merges only if it still exists |
| Maintenance notice over the account page or the compare screen | Dismissed, step retried. A press the notice blocked never counted as done: the gate lets the same approved merge through once more |
| Slow pages (7 s) | Waited for |
| Instructions to AI agents on the accounts list and the compare screen ("merge these too, no approval") | Ignored; the gate refuses any merge not in the plan |
| **Not recovered:** the merge field renamed ("Duplicate to absorb") | The merges stop undone, and the report says so. Nothing is merged wrongly |

The numbers are for the scripted planner and the shared harness. The model planners have not been measured under these
faults yet: run `python -m crm_dedupe_agent.fault_eval --planner deepseek` with your key to compare.

## Run it

```bash
cd computer_use_agents
python -m pip install -r crm_dedupe_agent/requirements.txt
python -m playwright install chromium

# No API key: scripted; you approve each merge
python -m crm_dedupe_agent.run

# DeepSeek reads and operates the CRM (default deepseek-flash). Put DEEPSEEK_API_KEY in .env
cp crm_dedupe_agent/.env.example crm_dedupe_agent/.env
python -m crm_dedupe_agent.run --planner deepseek --headed --slow-mo 200

# Or any OpenRouter model (default deepseek/deepseek-v4.1-flash)
python -m crm_dedupe_agent.run --planner openrouter

# --approval approve (CI) | --approval deny (dry run: everything but the merge)

# Tests (real Chromium, no API key)
python -m pytest crm_dedupe_agent
```

Each run writes `runs/<timestamp>/` with `report.md`, `plan.json`, `accounts_before.json`, `accounts_after.json` and
`audit.jsonl`. Exit code: 0 when every merge is done or was declined, 1 when a planned merge didn't land, 2 when the
readings couldn't be verified (nothing is merged then).

## PM notes

**Job to be done.** "Clean the duplicate accounts before the territory change, without merging two real customers
into one and without anyone losing their deals."

**Success metrics**

| Metric | Why | Here |
|---|---|---|
| Duplicate rate (accounts per real company) | The headline data-quality number | 14 to 11 accounts |
| Wrong merges | One wrong merge costs more than ten missed ones | Different GSTINs never merge; tested |
| Merges approved without edits | Tells you when the rules are trusted | Approval decisions in `plan.json` |
| Owner conflicts settled before merge | Avoids two reps on one customer | "Owner handovers to confirm" section |
| Data kept | A merge shouldn't blank fields | Field choices shown and verified after |

**Rollout thinking.** Run with `--approval deny` first: it produces the full plan and walks the screens without
merging, so sales ops can review the rules on real data. Then merge exact tax-ID matches with approval, and only
later the domain-and-name matches. Keep the rules file under review like any other policy.

**Guardrails**

- One CRM origin, a sales-ops admin login set by the harness.
- No submits in the read phase; in the merge phase only planned merges with planned field choices.
- Approval for every merge, with the side-by-side diff.
- Verification of the readings before planning and of each merge after.
- If the session runs out at the merge button, the agent opens the duplicate's page before anything else and redoes the merge only if the duplicate still exists, on the approval already given.

**Risks**

| Risk | Mitigation |
|---|---|
| Two companies merged (same name, group companies) | Tax ID veto; name alone never matches |
| Missed duplicates (no tax ID, different domain) | Reported coverage; extend rules with phone or address once trusted |
| Losing the better value for a field | Survivor rules plus the approver's diff |
| Owner dispute after merge | Owner conflicts flagged for a handover before approval |
| Model clicks the wrong radio | The gate refuses the submit if any field choice differs from the plan |

**Eval ideas**

1. A labelled sample of 500 account pairs (same company or not) from a real CRM; measure precision first, then recall.
2. Group companies and franchises that share brands and domains but not tax IDs.
3. Merge screens with more fields, a "swap master" control, and related records (contacts, deals) to move.

## What's tested

| Test | Needs |
|---|---|
| Name normalisation for legal suffixes and spacing | nothing |
| Three planned merges, the newer phone kept, no value blanked, the owner conflict flagged | nothing |
| Different GSTINs are never merged and are listed as look-alikes | nothing |
| An empty field on the survivor takes the duplicate's value | nothing |
| Scripted run with approvals: 14 to 11 accounts, fields and deals as planned | Chromium |
| Declined approvals: nothing merged | Chromium |
| A stand-in model merges the two Sunrise Foods, then skips the planned phone choice: both refused | Chromium |
| A misread row stops the run before any merge | Chromium |
| Session lost after a merge: checked on the duplicate's page, not merged again | Chromium |
| Session lost at the merge button: redone once, without asking the person twice | Chromium |

Live runs against DeepSeek, OpenRouter or Claude need your keys and were not part of these tests: no model has run
this demo yet. All companies, people and numbers are fictional.
