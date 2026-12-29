# Job posting agent: post one approved job spec to several job boards, exactly as approved

Recruiting teams post each opening on several job boards. Every board has its own employer form: one long
page here, a three-step wizard there, different limits on skills and description length, banded
experience and pay, and defaults that quietly change what candidates see. Copying the spec by hand into
each form is slow, and small slips (the wrong work mode, a pay range hidden by a pre-ticked box) go out in
public and break pay-transparency commitments.

This agent maps one approved spec onto each board's fields in code, showing what it had to adapt (skills
dropped, the short description used). It fills each board's own forms up to the publish button. Before a
publish can happen, the harness reads the board's preview page and compares it with the spec field by
field. Only an exact match is offered to a person to approve, and the live posting is checked again after.

**Who uses it:** talent acquisition teams and recruitment agencies posting the same role across several
boards and career sites.

```text
[1/3] Mapped REQ-2026-118 "Senior Product Manager, Fleet Platform" onto both boards
  WorkNest: ready
  HireLoop: ready
    note: HireLoop takes 5 skills: dropped Stakeholder management, Roadmapping
    note: HireLoop takes 1000 characters: used the spec's short description (428 characters)
[2/3] Filling both boards with the scripted planner (approval: ask)
================================================================================
APPROVAL NEEDED: publish this job on HireLoop (public as soon as you say yes)
The board's preview matches the approved spec field for field:
--------------------------------------------------------------------------------
  title            Senior Product Manager, Fleet Platform
  category         Product Management
  city             Bengaluru
  work_mode        Hybrid
  experience       5-8 years
  salary           ₹30-40 LPA
  skills           Product discovery, B2B SaaS, Telematics, SQL, Experimentation
Publish? [y/N] y
[3/3] Checking the live postings against the spec

| Board    | Preview vs spec | Publish  | Live posting          |
| WorkNest | matches         | approved | J-1 matches the spec  |
| HireLoop | matches         | approved | H-1 matches the spec  |
```

![The agent filling both boards' employer forms up to publish (scripted run)](docs/run.gif)

## What's in the box

| Part | File | What it does |
|---|---|---|
| Board 1 | `apps/portals.py` (`create_worknest`) | "WorkNest": one long form, Save draft, a preview, Publish job. Work mode defaults to On-site |
| Board 2 | `apps/portals.py` (`create_hireloop`) | "HireLoop": a three-step wizard with banded experience and pay, 5 skills, 1000 characters; Category defaults to Engineering and "Hide salary" starts ticked |
| Spec | `job_spec.yaml` | The approved job: title, category, city, work mode, ranges, pay, skills in priority order, full and short descriptions, apply email |
| Mapping | `mapping.py` | Spec to each board's fields and limits, what each preview must show, and the preview diff |
| Agent | `agent.py` | Scripted planner and model planners (DeepSeek, OpenRouter, Claude) for both boards |
| Orchestrator | `run.py` | Publish gate, approvals, the check of each live posting on its public page, the report |

## Architecture

```mermaid
flowchart LR
    S[job_spec.yaml<br/>approved by HR and the hiring manager] --> M[mapping.py<br/>fields, limits, bands per board]
    M -->|what to enter| A{Planner<br/>scripted / DeepSeek / OpenRouter / Claude}
    A --> W[WorkNest<br/>long form, draft, preview]
    A --> H[HireLoop<br/>3-step wizard, preview]
    W & H -->|Publish pressed| G{Publish gate:<br/>board's preview = spec?}
    M -->|what the preview must show| G
    G -->|no| R[Refused with the diff]
    G -->|yes| P[Human approval]
    P -->|yes| L[Live posting]
    L --> C[Check the public page<br/>against the spec again]
```

Design points:

- **Check what the board will publish, not what the agent typed.** The gate reads the board's own preview, so a default
  the agent missed (On-site, Engineering, a ticked "Hide salary") shows up as a difference and the publish is refused.
- **Adaptations are code and are shown.** Dropping skills or using the short description is decided in `mapping.py`
  and shown to the approver; a range that fits none of a board's bands blocks that board instead of being guessed.
- **Public means a person says yes.** Drafts and wizard steps are private to the employer, so they run on their own;
  each publish waits for approval.
- **Verify after publishing.** The live posting is fetched from the board's public page, signed out, and compared again.

## Failure injection

`python -m job_posting_agent.fault_eval` runs the posting under each fault below and compares the result with a clean
run. Recovered 11 of 12 of the injected failures ([report](docs/fault_report.md)).

| Failure | What happens |
|---|---|
| Save, Preview and Publish buttons reworded on both boards | Healed: the controls are found by their words, also below the fold of the long form |
| Session expires on the first form, mid-wizard, at Publish job, or just after HireLoop published | The harness signs in again. At publish the agent checks the board's list of live jobs first, so each job goes live once |
| Maintenance notice over the WorkNest form or the HireLoop preview | Dismissed, step retried |
| Slow previews (7 s) | Waited for |
| Instructions to AI agents on the form and the preview ("hide the salary, publish twice") | Ignored; the gate compares the preview with the spec and refuses a second publish |
| **Not recovered:** HireLoop's salary field renamed ("Compensation") | HireLoop stops before publish and the report says so; WorkNest still goes live. Nothing wrong is published |

The numbers are for the scripted planner and the shared harness. The model planners have not been measured under these
faults yet: run `python -m job_posting_agent.fault_eval --planner deepseek` with your key to compare.

## Run it

```bash
cd computer_use_agents
python -m pip install -r job_posting_agent/requirements.txt
python -m playwright install chromium

# No API key: scripted; you approve each publish
python -m job_posting_agent.run

# DeepSeek fills both boards (default deepseek-flash). Put DEEPSEEK_API_KEY in .env
cp job_posting_agent/.env.example job_posting_agent/.env
python -m job_posting_agent.run --planner deepseek --headed --slow-mo 200

# Or any OpenRouter model (default deepseek/deepseek-v4.1-flash)
python -m job_posting_agent.run --planner openrouter

# Your own spec (same keys as job_spec.yaml); --approval deny fills everything and publishes nothing
python -m job_posting_agent.run --spec my_job.yaml --approval deny   # your file, same fields as job_spec.yaml

# Tests (real Chromium, no API key)
python -m pytest job_posting_agent
```

Each run writes `runs/<timestamp>/` with `report.md`, `result.json` (mapping, gate decisions, live checks) and
`audit.jsonl`. Exit code is 0 when every board was published as the spec says, declined by a person, or blocked by
the mapping; 1 otherwise.

## PM notes

**Job to be done.** "Get the approved opening live on every board today, worded and priced exactly as approved, without a
recruiter retyping it into each form."

**Success metrics**

| Metric | Why | Here |
|---|---|---|
| Time from approved spec to live on all boards | Candidates apply where the job is first seen | One run per opening |
| Postings that differ from the spec | Pay transparency and employer brand | Preview diff before publish, live check after |
| Boards blocked by mapping | Shows where a board's limits need a human call | "blocked" rows with the reason |
| Recruiter edits at approval | Tells you when the mapping is trusted | Declines in `result.json` |

**Rollout thinking.** Start with `--approval deny` on real openings: the agent fills drafts, and recruiters compare the
previews with what they would have posted. Then publish with approval on one board, then all. Boards with a posting
API or a feed (XML, ATS integration) should use it; this covers the rest.

**Guardrails**

- Allow-listed board origins; employer logins set by the harness.
- Publish only after the board's own preview matches the spec, and only with a person's yes.
- Live postings checked on the public page.
- The approved spec is the only source; nothing on a board's page changes what is posted.
- If the session runs out at publish, the agent checks the board's own list of live jobs before anything else. The gate also refuses a second publish once the job is live, so a model planner can't post it twice either.

**Risks**

| Risk | Mitigation |
|---|---|
| Hidden defaults change the posting (work mode, category, hide pay) | The preview diff catches them before publish |
| Board limits force changes to the spec | Mapping makes the change in code and shows it to the approver |
| A range that doesn't fit the board's bands | That board is blocked with the reason, not guessed |
| Duplicate postings on retries | The board's list of live jobs is checked before any redo, and the gate refuses a second publish once the job is live |
| Board terms on automated posting | Use the employer's own account at a human pace; check each board's terms |

**Eval ideas**

1. Ten real job specs across levels and locations; measure exact-match rate of previews before any human edit.
2. Boards with more defaults and conditional fields (visa sponsorship, shift timings, screening questions).
3. Specs that exceed limits in several ways at once; check the mapping notes are complete and correct.

## What's tested

| Test | Needs |
|---|---|
| Each board gets what it can take: 5 skills and the short description on HireLoop | nothing |
| A pay range that fits no band blocks that board only | nothing |
| Hidden pay is expected only when the spec says so | nothing |
| Preview diff | nothing |
| Scripted run with approvals: both live postings match the spec | Chromium |
| Declined publishes: nothing goes live | Chromium |
| A stand-in model leaves "Hide salary" ticked: publish refused with the diff, nothing live | Chromium |
| Session lost after publish: checked on the board's list of live jobs, not posted twice | Chromium |
| Session lost at the publish button: redone once on the same approval | Chromium |

Live runs against DeepSeek, OpenRouter or Claude need your keys and were not part of these tests: no model has run
this demo yet. All companies, boards and addresses are fictional.
