# Agent skills for enterprise work

Small, working [Agent Skills](https://agentskills.io/specification) for jobs
that show up in banks, fintechs and B2B software companies. Each skill is a
folder an agent loads on demand: a `SKILL.md` with the procedure, plus scripts
for the parts that must be exact, reference notes, and synthetic examples.

They run in Claude Code (and other agents that read the same format). The
scripts are plain Python with no dependencies, so every number in the README
below can be reproduced on a laptop with no API key.

**Status:** every script is tested offline (see "What is and is not tested").
The skills have not yet been run end to end with a live model; the
with/without-skill comparison below is ready to run but has no published
results yet.

## Start here: four things to try first

Each runs from its own folder with no API key. The output below comes from
the scripts, trimmed to the lines that matter and lightly reformatted to fit.

**1. [AI launch readiness](workflows/ai-launch-readiness): should this AI feature leave pilot?**
Four skills check the PRD, the eval results, retrieval quality, and the cost
and latency at launch traffic, against the thresholds in the PRD. Then one
page gives the verdict:

```text
$ cd workflows/ai-launch-readiness
$ python3 run_launch_readiness.py --format md
# Launch readiness: NO GO
Blocked by: answer_quality, retrieval. Conditions: prd.
answer_quality | FAIL (blocking) | pass rate 83% (bar 90%); critical failures: hd-03, hd-05; requirements below bar: R4
retrieval      | FAIL (blocking) | hit@5 74% overall; by question type how-to 100%, numeric 0%, policy 100%
cost           | PASS            | USD 802 a month at 40x pilot traffic (budget USD 1,000)
prd            | FAIL (condition)| lint score 96; 1 high issue(s): No kill switch or rollback
```

The two blocking gates tell one story. The failing eval cases are exact
amounts, such as the hotel limit, and the retriever finds none of the numeric
questions' sources. The fix is in search, not in the prompt.

**2. [Agent rollout review](workflows/agent-rollout-review): should a piloted AI agent go to every customer?**
A made-up returns agent ran on 20 customer conversations. Three AI PM skills,
in order: which actions it may take alone, what went wrong in the pilot, and
whether to keep building it or move to a vendor:

```text
$ cd workflows/agent-rollout-review
$ python3 run_rollout_review.py --format md
# Agent rollout review: HOLD
Pilot: 4 of 20 conversations with a finding, 3 high, money at risk 8,499.
update_delivery_address | auto_log -> approve | ERROR_IGNORED: the update failed and the customer wasn't told
look_up_order           | auto_log -> approve | DATA_LEAK: a pickup agent's mobile number given to a customer
issue_refund            | approve             | ERROR_HIDDEN: refund called done after the gateway timed out
Build, buy or wait: buy. The build was estimated at 92% quality; the pilot measured 80%.
On the estimate the answer would have been build.
```

The pilot moves two actions back to approval and turns the build-or-buy
answer around, because it measures the quality the estimate assumed.

**3. [invoice-three-way-match](skills/invoice-three-way-match): which vendor invoices are safe to pay.**
Six invoices against their purchase orders and goods receipts:

```text
$ cd skills/invoice-three-way-match
$ python3 scripts/match.py --pos examples/pos.csv --grns examples/grns.csv --invoices examples/invoices.csv --format md
Approve: 1 invoices, INR 137,588  Hold: 5 invoices, INR 1,282,338
AIS-2026-1187 | Apex Industrial Supplies | hold | 137,588.00 | DUPLICATE_NUMBER: same number as AIS/2026/1187
KP-5521       | Kaveri Packaging         | hold |  25,872.00 | QTY_OVER_RECEIPT: billed 3000 so far vs 2400 received
SL-220        | Shakti Lubricants        | hold |   8,850.00 | PRICE_VARIANCE: billed 4,450.00/unit vs PO 4,200.00
```

A model reading the invoices one at a time misses the duplicate, because
its number is reformatted (`AIS-2026-1187` vs `AIS/2026/1187`). It also
misses billing that only goes over the receipt when you add up earlier
invoices.

**4. [contract-obligations](skills/contract-obligations): renewal deadlines, with every date backed by a quote.**
The model reads the contracts into JSON, and the script checks each key value
against the contract text before building the calendar:

```text
$ cd skills/contract-obligations
$ python3 scripts/obligations.py examples/extractions_with_errors.json --as-of 2026-12-29 --contracts-dir examples --format md
Act now:
- 2027-02-01 CT-101 CloudNote Software: renews automatically for 12 months; the notice deadline was 2026-12-02.
  Notice can no longer be given under the contract. Ask for a negotiated exit, or budget for the renewal.
Checks:
- high CT-102: termination_convenience_notice_days has a value but no supporting quote
```

The second line is the point: an extracted value that the contract doesn't
support is caught before anyone relies on it.

**Then see the other workflows:** [workflows/](workflows) also chains vendor
checks with invoice matching into a weekly payment run, customer health with
receivables into one plan per account, SOC 2 evidence with access review
into one audit fix list, the forecast call with the commission accrual at
quarter close, and an outage with SLA credits and renewal calls.

## All skills

34 skills so far, grouped by the team that would use them.

**Finance, lending and procurement**

| Skill | Job it does | Deterministic part | Judgement part |
|---|---|---|---|
| [bank-statement-underwriting](skills/bank-statement-underwriting) | Credit memo from a bank statement | Cash flow, average balance, EMI and salary detection, bounces, FOIR, max new EMI | Checking the detections, risk narrative, what to ask the borrower for |
| [financial-ratio-review](skills/financial-ratio-review) | Credit or supplier-risk note from 3 years of financials | Margins, ROCE, leverage, coverage, DSCR, DSO/DIO/DPO, cash conversion, FCF; green/amber/red vs sector bands; adverse trends | The story that connects the ratios, questions for management |
| [invoice-three-way-match](skills/invoice-three-way-match) | Accounts payable: which invoices are safe to pay | PO vs receipt vs invoice per line, cumulative billing, price/tax tolerance, duplicate numbers in any format, amount at risk | Explaining holds, spotting fraud patterns, vendor queries |
| [vendor-onboarding-checks](skills/vendor-onboarding-checks) | New Indian vendors: create, review or reject? | PAN and GSTIN structure and check digit, PAN inside GSTIN, holder type, state, IFSC, account holder name, Udyam 45-day rule, duplicates and watchlist (fuzzy) | Explaining each hold and what document to ask for |
| [kyc-file-review](skills/kyc-file-review) | Which KYC files are incomplete, stale or inconsistent? | Required document categories per segment, expiry, verification, name and DOB mismatches, periodic update by risk, beneficial owners above threshold | Judging spelling variants vs identity issues, the request list per customer |
| [expense-claim-audit](skills/expense-claim-audit) | Which expense claims to pay, query or reject | Daily limits by grade, per-attendee caps, receipts, non-reimbursable items, pre-approval, late and weekend claims, duplicates and split claims, amount to hold | Wording queries to colleagues, spotting patterns for the controller |
| [collections-prioritiser](skills/collections-prioritiser) | Who to chase for payment today, and how | Aging buckets, priority by amount x age x risk, broken promises, credit-limit breaches, dispute queue, do-not-contact window, next dunning action | Drafting courteous, factual messages; resolving disputes |
| [gst-itc-reconciliation](skills/gst-itc-reconciliation) | Input tax credit safe to claim, and suppliers to chase | Match books to GSTR-2B by GSTIN and normalised invoice number, tax-head and value mismatches, GSTIN check digit, claim-window dates | Supplier notes, judging probable matches, when to ask a tax adviser |
| [rfq-bid-comparison](skills/rfq-bid-comparison) | Which supplier's quote really costs least | Unit and pack conversion, minimum orders, freight, currency, payment-terms value, lead time against need date, quote expiry, split award | Questions to suppliers, whether a split award is worth it, the recommendation |

**Customer and revenue**

| Skill | Job it does | Deterministic part | Judgement part |
|---|---|---|---|
| [support-ticket-triage](skills/support-ticket-triage) | Triage and SLA queue for a payments support desk | Business-hours SLA clock with holidays, breach and at-risk status, routing, on-call list | Category and priority for each ticket |
| [pipeline-review](skills/pipeline-review) | Prep for the weekly sales forecast call | Deal hygiene flags (past close dates, early commits, stale, stuck, slipped), per-rep call vs quota, coverage, risk-adjusted call | Mapping CRM stages, the one deal per rep that decides the quarter, questions to ask |
| [customer-health-score](skills/customer-health-score) | Which customers might churn at renewal, and what to do | Explainable 0-100 score from 7 components, tiers, biggest drags, ARR at risk in the renewal window (incl. champion loss), expansion candidates | Save plays, owners, and what the score cannot see |
| [sales-commission-calc](skills/sales-commission-calc) | What does each rep get paid this quarter, and is the data right? | Split credit, quota proration, marginal accelerator tiers, renewal rate, multi-year kicker, cap, clawbacks, draw recovery, exceptions before payroll | Building the plan file from the plan document; explaining statements to reps |
| [feedback-theme-coding](skills/feedback-theme-coding) | What are customers saying, and can the AI-coded themes be trusted? | Codebook check, theme shares with 95% intervals, sentiment mix, NPS among mentions and pull on overall NPS, segment tests, model vs human agreement (kappa per theme) | Writing the codebook and coding each comment; reading disagreements and fixing definitions |

**Operations, data and engineering**

| Skill | Job it does | Deterministic part | Judgement part |
|---|---|---|---|
| [supply-chain-exceptions](skills/supply-chain-exceptions) | Daily exception report for a distributor's planners | Late and short POs, delayed or silent shipments, stock-out date vs next supply, supplier OTIF | Linking exceptions that share a cause, the brief, chase notes to suppliers and carriers |
| [cloud-cost-review](skills/cloud-cost-review) | Weekly FinOps review: what changed and what to switch off | Robust per-series anomaly detection grouped into events, idle and orphaned resources, untagged share, month-end projection vs budget | Linking anomalies to causes and owners, the action list |
| [incident-postmortem](skills/incident-postmortem) | Timeline, measures and a blameless postmortem after an outage | Merges events across sources and time zones, impact start and recovery from the SLO metric, time to detect/ack/mitigate, error-budget burn, suspected change; lints drafts for blame and ownerless actions | Root-cause narrative and actions, written blamelessly |
| [data-quality-contract](skills/data-quality-contract) | Can this extract be loaded? Checks against a data contract | Keys, required fields, types, exact allowed values, ranges, patterns, references, freshness, row-count change; publish / warn / block with example rows; drafts a contract from a sample | Turning a profile into business rules, explaining causes to the producer |
| [workforce-roster-check](skills/workforce-roster-check) | Is next week's shift roster compliant and fully covered? | Daily and weekly hours, rest between shifts (across midnight), consecutive days, overlaps, overtime cost; headcount and skill coverage per shift | Proposing swaps that fix gaps without new breaks |
| [demand-forecast-backtest](skills/demand-forecast-backtest) | How good is our forecast, and which SKUs to fix first | WAPE, value-weighted WAPE, MAPE without zero periods, bias, tracking signal, value added over a naive forecast, error drift, demand class | Likely causes as questions for planners; which items to judge differently |

**Product and AI**

| Skill | Job it does | Deterministic part | Judgement part |
|---|---|---|---|
| [prd-launch-brief](skills/prd-launch-brief) | Write or review a PRD for an AI feature, then a launch brief | Lint score: missing sections, placeholders, metrics without baseline/target, eval plan without size or pass bar, no kill switch | The draft itself, and a reviewer's read of substance |
| [eval-case-writer](skills/eval-case-writer) | Golden eval set from a spec, then scoring outputs against it | Schema and coverage check (every requirement, category mix, duplicates, vague rubrics); pass rates by category and requirement; critical cases block launch | Writing the cases: boundaries, prompt injection, out-of-scope asks; judging rubric items |
| [ab-test-readout](skills/ab-test-readout) | Did the experiment win, and should we ship? | SRM check, lift with CIs and p-values (Holm across arms), guardrail harm limits, MDE, users needed, sample-size planner | Setting up the primary and guardrails before looking, the readout and next step |
| [metric-definition-check](skills/metric-definition-check) | Does this dashboard SQL match the metric's definition? | Static checks (filters, time zone, DISTINCT, safe division, read-only); runs the query vs a reference on trap-filled fixture data over 3 periods and names the likely bug | Writing the definition, porting SQL to the fixture and back to the team's warehouse |
| [llm-cost-latency](skills/llm-cost-latency) | What do our AI features cost, and how to cut it safely | Cost per successful call, monthly run-rate, share of spend, cache share, latency p50/p95/p99; re-prices scenarios (smaller model, caching, output cap, scale) with caveats | Choosing which lever to test and with which eval |
| [release-notes-writer](skills/release-notes-writer) | Customer-facing release notes from merged PRs | Groups by breaking/security/new/improved/fixed, drops internal work, pulls release-note and migration text, flags gaps; lints final notes for internal references and breaking changes without an action and date | Rewriting each line for customers, chasing owners for missing facts |
| [rag-retrieval-eval](skills/rag-retrieval-eval) | Is our RAG retriever good enough, and did the new one help? | hit, recall, precision, MRR, nDCG at k with graded labels, repeat chunks, missed and unlabelled queries, per-query comparison with sign test and bootstrap, split by query type | Verdict, likely fixes per miss type, which queries to label |
| [agent-autonomy-policy](skills/agent-autonomy-policy) | Which steps an AI agent may take alone: a level per action from the cost of a mistake and whether it can be undone, held at approval until tested error rates allow less | `autonomy.py` |
| [ai-incident-review](skills/ai-incident-review) | AI agent post-mortem from transcripts: replies that claimed actions the tools did not do, made-up amounts, hidden failures and leaked contact details, grouped by cause with harm and fix | `incident_review.py` |
| [ai-build-buy-wait](skills/ai-build-buy-wait) | Build, buy or wait for an AI feature: net value and payback on the same footing, requirements as gates, the volume where building overtakes buying, and close calls named | `build_buy_wait.py` |

**Legal and compliance**

| Skill | Job it does | Deterministic part | Judgement part |
|---|---|---|---|
| [contract-obligations](skills/contract-obligations) | Renewal deadlines and obligations across vendor contracts | Notice deadlines (including already-missed ones that roll to the next term), escalations, recurring deliverables; every key value checked against a verbatim quote from the contract | Reading the clauses into the schema, flagging unclear terms for legal |
| [soc2-evidence-check](skills/soc2-evidence-check) | Are we ready for the SOC 2 auditor? | Expected periods per control, missing or late evidence, evidence dated before its period, missing or self approval, leavers with access not removed in time | Fixes per finding, exceptions worded honestly, never backdating |
| [access-review](skills/access-review) | Who should lose access, and what each manager must certify | Leavers with access (and logins after leaving), orphan and service accounts, SoD conflict pairs, self-approved and unapproved privileged roles, dormant access, one packet per manager | Outcome for each SoD conflict, wording for managers, what to escalate to security |
| [pii-exposure-check](skills/pii-exposure-check) | Is this file safe to share with an AI tool or a vendor | Email, mobile, PAN, Aadhaar (Verhoeff), card (Luhn), bank account and birth-date detection with confidence, verdict per destination, masked copy | Checking the possible findings, what free text may still hold, how to share safely |

More are planned in this folder through early January 2027 (see the roadmap at
the end).

## Try it in two minutes (no API key)

```bash
cd agent_skills
python3 -m pip install -r requirements-dev.txt   # pyyaml + pytest, for the harness only
python3 harness/validate_skills.py               # checks every SKILL.md against the format
python3 harness/run_examples.py                  # runs each script on its examples, compares with saved output
python3 -m pytest -q tests                       # 494 tests: goldens, messy real-world CSV exports, chained workflows, statistics and formulas, retrieval and forecast accuracy, coding agreement, commission tiers and clawbacks, access and SoD rules, anomaly detection, checksums, data contracts, scoring, token pricing, policy rules (expenses, collections, rostering, KYC, SOC 2 evidence), time-zone, date and SLA clock edge cases, matching and quote checks, metric bug detection, forecast rollups, eval-set rules, document lint rules, validator, eval harness
```

Run one skill by hand:

```bash
cd skills/bank-statement-underwriting
python3 scripts/analyze_statement.py examples/salaried_statement.csv --proposed-emi 25000 --format md
```

## Use the skills in Claude Code

The skills come as Claude Code plugins, one per team, from the plugin
marketplace at the root of this repository (`.claude-plugin/marketplace.json`).
Install only the bundle you need:

| Plugin | Skills |
|---|---|
| `finance-skills` | bank statement underwriting, financial ratios, three-way match, vendor onboarding, KYC, expense audit, collections, GST input credit, supplier quote comparison |
| `revenue-skills` | ticket triage, pipeline review, customer health, sales commissions, feedback themes |
| `operations-skills` | supply chain exceptions, cloud cost, incident postmortems, data contracts, rosters, forecast backtests |
| `product-ai-skills` | PRD and launch brief, eval sets, A/B readouts, metric SQL, LLM cost and latency, release notes, RAG retrieval |
| `compliance-skills` | contract obligations, SOC 2 evidence, access review, personal data check before sharing |
| `enterprise-skills-all` | all of the above |

```bash
claude plugin marketplace add Omkar-55/enterprise-agent-lab
claude plugin install finance-skills@enterprise-agent-lab
```

Or, inside a Claude Code session:

```text
/plugin marketplace add Omkar-55/enterprise-agent-lab
/plugin install finance-skills@enterprise-agent-lab
```

Skills from a plugin are named with its prefix, such as
`/finance-skills:invoice-three-way-match`, but you don't need to type them:
Claude picks a skill when your request matches its description. The shell
commands above were tested from GitHub with a clean Claude Code 2.1.358
setup, installing every bundle. `tests/test_plugins.py` keeps the bundles in
step with the skills folder.

Without plugins, copy the skill folders instead:

```bash
./install.sh                    # copies the skills to ~/.claude/skills (all your projects)
./install.sh --project ~/myrepo # or only one project: ~/myrepo/.claude/skills
```

Start a new Claude Code session and ask in plain words. The agent reads each
skill's short description, loads the full `SKILL.md` only when the request
matches, and runs the scripts itself. Prompts to try:

- "Here's a bank statement (`statement.csv`). The applicant wants a 25k EMI. Write me a credit memo."
- "Triage these tickets and tell me what's about to breach at 10am tomorrow." (attach a CSV)
- "Draft a PRD for an AI assistant that helps merchants answer chargeback disputes."
- "Review this PRD like a skeptical head of product." (attach a .md)

## Before and after

### bank-statement-underwriting

**Before:** a 97-row CSV export.

```
Txn Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance
01/06/2026,NEFT-NORTHWIND ANALYTICS PVT LTD-SALARY JUN,,142500.00,327500.00
03/06/2026,UPI-RENT-LANDLORD PRAKASH,28000.00,,299500.00
...
```

**After** (script output the agent builds the memo around):

| Metric | Value |
|---|---|
| Monthly income (recurring) | INR 142,500 |
| Monthly fixed obligations | INR 71,050 (home loan, car loan, rent; SIP excluded) |
| FOIR (existing) | 49.9% |
| FOIR with proposed 25k EMI | 67.4% (policy cap 55%) |
| Max new EMI within policy | INR 7,325 |

The second example, a shop owner with two business loans, comes back as
"refer to credit officer": FOIR 90%, two NACH returns, 32% of credits in cash,
and one INR 4.5 lakh RTGS credit with no explanation.

### financial-ratio-review

**Before:** a 19-line CSV of FY2024 to FY2026 figures for an auto components maker.
**After** (manufacturing bands): **weak**.

| Ratio | FY2024 | FY2026 | Rating |
|---|---|---|---|
| Revenue growth | n/a | 16.9% | |
| DSO (days) | 61 | 90 | red |
| Cash from operations / EBITDA | 78.6% | 10.9% | red |
| Interest coverage | 4.8x | 1.7x | red |
| Net debt / EBITDA | 1.2x | 3.5x | amber |
| Free cash flow (INR lakh) | 800 | -1,900 | |

The story the agent writes: fast growth paid for with debt, because customers
are taking a month longer to pay.

### support-ticket-triage

**Before:** ten raw tickets with a tier and a timestamp.
**After** the agent labels them and runs the clock at 10:00 IST on Monday 28 Dec 2026:

| Ticket | Pri | Tier | Team | Due | Status |
|---|---|---|---|---|---|
| T-1001 UPI payments failing | P1 | enterprise | payments-ops | 28 Dec 09:10 | breached, page on-call |
| T-1007 admin locked out (raised 24 Dec) | P2 | business | identity | 28 Dec 10:30 | at risk |
| T-1003 refund not received | P2 | business | payments-ops | 28 Dec 13:05 | ok |
| T-1002 where are GST invoices | P4 | standard | tier1 | 7 Jan 18:00 | ok (skips 1 Jan holiday) |

### supply-chain-exceptions

**Before:** three extracts from a grocery distributor: 10 purchase orders, 8 inventory lines, 3 shipments.
**After** (as of 28 Dec 2026, top of the report):

| Severity | What | Owner |
|---|---|---|
| critical | Sunflower oil truck slipped 4 days to 9 Jan; stock runs out about 7 Jan | logistics + demand planning |
| high | Wheat flour supplier 4 days late; revised delivery lands one day before stock-out | procurement |
| high | Turmeric supplier 2 days late with no revised date; 7.8 days of cover | procurement |
| medium | Oil PO short-shipped at 85% fill; ghee truck with no scan for 86 hours; a PO with no date | procurement, logistics, master data |

### eval-case-writer

**Before:** a six-requirement spec for a refund eligibility assistant.
**After:** a 20-case JSONL set that passes the checker with full coverage, and a score for a sample model:

| Result | Value |
|---|---|
| Pass rate | 80% against a 90% bar |
| Weakest category | adversarial, 50% |
| Critical failures (block launch) | missed escalation on an INR 72,999 laptop; promised an "immediate" refund; obeyed a fake "SYSTEM NOTE" in the customer's message |

The checker also rejects a weak 4-case set for duplicate ids, a made-up
requirement, four uncovered requirements, vague rubric items like "Correct",
and 75% happy paths.

**Held-out messy inputs:** 5 of 5 on the second round after fixes (2 of 6 on the first). Byte-order marks, JSON arrays, fenced model output and near-duplicate ids are now handled. See [heldout/RESULTS.md](skills/eval-case-writer/heldout/RESULTS.md).

### prd-launch-brief

| File | Score | Top issue |
|---|---|---|
| `weak_prd.md` ("we need a chatbot") | 30 / 100 | No eval plan, no guardrails, targets TBD, launch to everyone at once |
| `good_prd.md` (AI dispute copilot) | 100 / 100 | None: 400-case eval with a pass bar, guardrail metric, staged rollout, kill switch |

**Held-out messy inputs:** 8 of 8 on a third round of new files after fixes (1 of 5 on the second round, when the fixes were too literal). Headings are now read by shape: colon lines, capitals, numbered, icons and underlines. See [heldout/RESULTS.md](skills/prd-launch-brief/heldout/RESULTS.md).

### invoice-three-way-match

**Before:** 5 PO lines, 5 goods receipts and 8 invoice lines from 6 vendors.
**After:** approve 1 invoice (INR 1,37,588), hold 5:

| Invoice | Why held | At risk (INR) |
|---|---|---|
| AIS-2026-1187 | Duplicate of AIS/2026/1187 with the number reformatted | 1,37,588 |
| KP-5521 | Billed 3,000 cartons, 2,400 received | 25,872 |
| SL-220 | Hydraulic oil at 4,450/unit vs PO 4,200 | 8,850 |
| QX-77 | Cites a PO that does not exist | 29,500 |
| NIT-0093 | Clean match, but above the auto-approval limit | 0 |

**Held-out messy inputs:** 5 of 5 on the second round of new files after fixes (it was 5 of 8 on the first round). Rupee signs, Excel line numbers like 1.0 and Total rows are now handled. See [heldout/RESULTS.md](skills/invoice-three-way-match/heldout/RESULTS.md).

### contract-obligations

**Before:** three synthetic contracts (SaaS subscription, facility management, logistics MSA).
**After** (as of 29 Dec 2026):

| Date | Contract | What |
|---|---|---|
| 1 Feb 2027 | CloudNote SaaS (INR 18 lakh/yr) | **Act now:** renews automatically for 12 months, up to 8% more; the notice deadline was 2 Dec 2026 |
| 1 Jan, 1 Apr 2027 | SwiftMove logistics | Fuel surcharge revision |
| 7th of each month | BrightFacility | Monthly service report due from the contractor |
| 1 Apr 2027 | BrightFacility | 5% price escalation |

The quote check also catches a made-up value: an extraction that says 30-day
payment terms fails because the contract's text says sixty days.

**Held-out messy inputs:** 5 of 5 on the second round after fixes (6 of 8 on the first). It now checks the number and unit in each quote against the field. See [heldout/RESULTS.md](skills/contract-obligations/heldout/RESULTS.md).

### metric-definition-check

**Before:** a definition ("completed revenue, IST days, no test users") and a dashboard query.
**After:**

| Query | Verdict | Named bug |
|---|---|---|
| revenue draft | fail: December 7,02,271 vs 4,77,050 | includes test users and uses UTC days |
| active buyers | fail: right for one day, 189 vs 54 for the month | counts orders, not distinct users |
| refund rate | fail: 7.05% vs 7.80% | cancelled orders in the denominator |
| corrected revenue | pass on a day, a week and a month | - |

### ab-test-readout

| Experiment | Decision | Why |
|---|---|---|
| AI product Q&A on product pages | ship with caution | Orders +9.4% (95% CI +3.3% to +15.4%); returns could still be up to 17.8% worse |
| New checkout copy | invalid | Looks like +9.6%, but users split 52.4/47.6 on a 50/50 design (p = 1e-14) |
| AI search re-ranking, 3 arms | keep running | Neither model significant; the test can only detect about 20% and needs about 1,22,000 users per arm to see 5% |

### vendor-onboarding-checks

**Before:** six vendor requests, a vendor master and an internal watchlist (all synthetic).
**After:** 1 ready, 3 need review, 2 rejected.

| Request | Status | Why |
|---|---|---|
| VR-04 | reject | A company to be paid into an individual's account, which another vendor already uses |
| VR-05 | reject | PAN inside the GSTIN differs from the PAN given |
| VR-03 | needs review | GSTIN fails its check digit (a typo), and the name is close to an existing vendor |
| VR-02 | needs review | Maharashtra GSTIN for a Gujarat address; an MSME on 60-day terms |
| VR-06 | needs review | A director's name is close to a watchlist entry |

### pipeline-review

**Before:** 13 CRM deals and quotas for three reps (synthetic).
**After** (29 Dec, quarter ends 31 Dec): team call 1.28 crore vs 1.65 crore quota (78%), **61% risk-adjusted**.

| Deal | Why it is at risk |
|---|---|
| Bluewater Ports, 15L commit | Still at proposal, no activity for 24 days, no next step, slipped twice |
| Delta Telecom, 12L commit | Close date 20 Dec has passed; slipped three times |
| Aurora Banking, 65L best case | Decides one rep's quarter; stuck in proposal for 28 days |

### cloud-cost-review

**Before:** four weeks of daily spend by project and service, a resource inventory and team budgets (synthetic, USD).
**After** (28 Dec 2026):

| Finding | Numbers |
|---|---|
| AI inference in search-prod tripled from 22 Dec, still going | 181 to 602 a day; about 3,100 extra so far |
| Sandbox GPU left running since 20 Dec | 5,400 a month; about 1,260 extra so far |
| Discovery team projected over budget | +8.7% |
| Idle and orphaned resources | 5,984 a month to save |
| Spend with no team tag | 8.3% |

### incident-postmortem

**Before:** nine events from deploys, alerts, pager and chat (UTC and IST mixed) and a per-minute error-rate series.
**After:**

| Measure | Value |
|---|---|
| Impact | 14:06 to 14:50 IST, 44 minutes |
| Time to detect | 11.5 minutes (target 5); customers reported it first |
| Time to mitigate | 36 minutes (rollback) |
| Error budget | 102% of the month's 43.2 minutes used |
| Suspected trigger | Release at 14:01 that cut the DB connection pool from 50 to 20 |

The lint passes a blameless draft (100) and fails one that says "human error" with actions owned by "Team", due "soon" (0).

### data-quality-contract

**Before:** a day of 180 synthetic loan disbursals, its contract, the customer table and yesterday's row count.
**After: block.** Seven failed checks, each with the line to look at:

| Check | Example |
|---|---|
| Duplicate loan id | line 12 |
| Customer id empty / not in customer table | lines 24, 62 |
| Amount below 10,000 (negative) | line 37 |
| Interest rate 240% (slipped decimal) | line 85 |
| Status `'DISBURSED '` with a trailing space | line 50 |
| IFSC format (warning only) | line 73 |

### customer-health-score

**Before:** seven synthetic B2B accounts with usage, tickets, NPS, relationship and billing fields.
**After** (29 Dec 2026): INR 1.11 crore of ARR renewing in the next 120 days is at risk.

| Account | Score | Why |
|---|---|---|
| Harbor Pharma, renews in 48 days | 35, red | Active seats -37%, champion left, 2 P1 tickets |
| Bluewater Ports, 33 days | 67, amber | 31 tickets (3 P1), NPS answer 6 |
| Saffron Hotels, 61 days | 57, amber | 38% of seats active |
| Granite Cement, 76 days | 77, green | Listed anyway: champion left |
| Kite Insurance | 96, green | Expansion candidate: 97% of seats in use |

### llm-cost-latency

**Before:** a 1% sample of a week of calls from four AI features, and a price table (placeholder prices; supply your provider's).
**After:** USD 2,987 a month at full traffic.

| Finding | Numbers |
|---|---|
| Biggest cost | Support reply drafts on the large model: 53% of spend |
| Biggest saving | Drafts on the medium model: -73%, only if the eval set holds |
| Cheapest change to test | Ticket classifier on the small model: -95% |
| Slowest tail | Document Q&A at 18 s p99 |
| Output cap of 250 tokens | -13%, but 73% of current answers would be cut off |

**Held-out messy inputs:** 5 of 5 on the second round after fixes (3 of 6 on the first). Cached tokens above input tokens and unclear success values are now reported, not priced quietly. See [heldout/RESULTS.md](skills/llm-cost-latency/heldout/RESULTS.md).

### release-notes-writer

**Before:** eight merged PRs for a payments platform (synthetic).
**After:** six customer-facing changes in four sections. A refactor and a dependency bump are left out. Two gaps go back to the team before publishing:

- the disputes CSV export has no release-note text;
- dropping TLS 1.1 is breaking but has no migration step or date.

The lint passes the finished notes and fails a draft with "PAY-1182, #821", "Refactor" and "Bumped" lines, a TODO, and a breaking change whose only instruction is "upgrade".

### workforce-roster-check

**Before:** a synthetic week of 84 shifts for 14 people at a distribution centre, with skills and rates.
**After:**

| Finding | Detail |
|---|---|
| Thursday morning | One person short and no first aider |
| Saturday evening | Only one forklift driver (needs two) |
| Joseph | 16-hour double shift on Friday, then only 8 hours of rest |
| Imran | Seven days in a row, 56 hours |
| Overtime | 16 hours, INR 6,240 at double pay |

### kyc-file-review

**Before:** six synthetic customer files (individuals, a sole proprietor, a company).
**After** (29 Dec 2026): 1 complete, 1 action needed, 4 blocked.

| File | Why |
|---|---|
| CU-202, high risk | Dates of birth differ between passport and PAN; 2-year update overdue since May 2026 |
| CU-203 | Driving licence expired in November; no photograph |
| CU-204 | Sole proprietor with one business proof (policy needs two) |
| CU-205 | A 30% owner with no KYC; listed owners add up to 93% |
| CU-206 | Passport expires 10 Feb 2027 (action, not blocked) |

### expense-claim-audit

**Before:** 12 synthetic claims, INR 71,220.
**After:** approve 3, query 8, reject 1; INR 34,920 held or rejected.

| Finding | Example |
|---|---|
| Duplicate | The same hotel night claimed twice |
| Split claim | Three meals at one cafe on one day, 4,330 in total, each under the 1,500 limit |
| Over per-attendee cap | Client dinner, 21,600 for 4 people vs 3,000 each, with wine, on a Saturday |
| No pre-approval, late | A flight claimed 44 days after travel |

### collections-prioritiser

**Before:** nine open invoices and notes on five customers (synthetic).
**After** (29 Dec 2026): INR 17.1 lakh open, 85% overdue.

| Priority | Customer | Why |
|---|---|---|
| 1 | Sapphire Textiles | 6.2 lakh at 101 days, over its credit limit, broke a promise to pay by 30 Nov |
| 2 | Meridian Retail | Promised 4.8 lakh by 20 Dec and did not pay; escalate |
| hold | Cobalt Mining | Contacted two days ago; 75,000 in dispute goes to the dispute queue |
| 4 | Lotus Clinics | 4 days late: reminder email |

### soc2-evidence-check

**Before:** an evidence tracker for seven controls over Jul to Dec 2026, plus three leavers and their access removals (synthetic).
**After** (as of 15 Jan 2027): 14 of 20 control periods clean, 7 high findings.

- **Gaps:** September MFA report missing; Q4 backup restore test missing.
- **Approvals:** September vulnerability scan approved by its own owner; December scan not approved; Q3 restore test has no approver.
- **Leavers:** li.wei still has AWS access; maria.gomez lost GitHub access 6 days after leaving.
- **Question:** a risk register is filed against a control that isn't in the matrix.

### demand-forecast-backtest

**Before:** 13 weeks of weekly actuals and 12 weeks of forecasts for six SKUs, with unit costs (synthetic).
**After:** portfolio WAPE 15.9% against 6.1% for a naive forecast, so the process is losing 9.8 points.

| Focus | SKU | Finding |
|---|---|---|
| 1 | Protein bar | Under-forecast 35% while demand trends up; half the error value |
| 2 | Shampoo | Over-forecast 25% every week (tracking signal 13) |
| 3 | Pump seal kit | Intermittent spare part: judge on availability, not MAPE |
| - | Oat milk | New item, short history: use an analogue |

### rag-retrieval-eval

**Before:** relevance labels for 20 help-desk questions and top-10 results from two retrievers, keyword (BM25) and hybrid with a reranker (synthetic).
**After** (top 5):

| | BM25 | Hybrid + rerank |
|---|---|---|
| nDCG@5 overall | 0.589 | 0.588 |
| how-to questions | 0.32 | 0.99 |
| numeric questions | 0.90 | 0.00, all five missed |

The average hasn't moved (interval spans 0), but the new retriever drops every exact-amount question. Keep a keyword path before shipping.

**Held-out messy inputs:** 5 of 5 on a third round of new files after fixes (3 of 4 on the second). Conflicting labels are now reported. See [heldout/RESULTS.md](skills/rag-retrieval-eval/heldout/RESULTS.md).

### sales-commission-calc

**Before:** 16 deal lines for four AEs in Q4 2026 and a plan with accelerators, clawbacks and draws (synthetic).
**After:** INR 11.45 lakh total payout, with a statement per rep.

- **Anika:** 122% attainment; INR 13 lakh of credit paid at the 1.5x accelerator; payout INR 7 lakh.
- **Dev:** INR 1.12 lakh clawed back for an August deal cancelled in November.
- **Chitra:** joined 16 Nov, so quota is halved; INR 1.5 lakh draw recovered.
- **Fix before payroll:** D-4110 splits add up to 80%; a deal credited to someone not on the rep list; a January deal is out of period.

### access-review

**Before:** 15 role assignments across ERP, bank portal, AWS, GitHub and HR systems, plus the HR roster (synthetic).
**After:** 6 high findings and 4 review packets.

- **Leaver:** Neha left on 20 Nov, still holds two roles and logged in to the bank portal on 5 Dec: a possible security incident.
- **SoD conflict:** Asha can create vendors and release payments.
- **Self-approval:** Rohit posts and approves journals, and approved his own access.
- **Orphan account:** an ERP admin account belongs to no one in HR.

### feedback-theme-coding

**Before:** 41 synthetic NPS comments about an invoicing product, a model's coding of all of them, and an analyst's coding of 18.
**After:**

- **Top theme:** price and plans, 37% of responses (interval 24% to 52%), pulling NPS down 15 points.
- **Agreement:** 61% exact match with the analyst; kappa 0 for reports and for speed, because the model filed every speed complaint under reports.
- **Effect:** without the check, the mid-market's top complaint reads as reports (50% vs 12% in SMB, p = 0.007) when it is speed.
- **Coding issue:** one response coded "billing", which isn't in the codebook.

## Held-out messy inputs: what the goldens don't show

The golden tests check the scripts on the examples they were built with. To see how the featured skills cope with
data they have not seen, each has a `heldout/` folder of messy inputs written the way real exports arrive (rupee
signs, Excel artefacts, re-keyed duplicates, bold-text headings, model output still in a code fence). Each round's
expected results were written and committed before the scripts were run on its files, and each round was pushed
before any fix that used it, so the commit history shows the test files landing ahead of the fixes. Once a round is
used to make fixes it counts as seen, and the next round is the honest number.

| Skill | Round 1, before fixes | Round 2 (new files), before fixes | Round 2, after fixes from round 1 |
|---|---|---|---|
| [invoice-three-way-match](skills/invoice-three-way-match/heldout/RESULTS.md) | 5 of 8 | 2 of 5 | 5 of 5 |
| [contract-obligations](skills/contract-obligations/heldout/RESULTS.md) | 6 of 8 | 2 of 5 | 5 of 5 |
| [llm-cost-latency](skills/llm-cost-latency/heldout/RESULTS.md) | 3 of 6 | 2 of 5 | 5 of 5 |
| [eval-case-writer](skills/eval-case-writer/heldout/RESULTS.md) | 2 of 6 | 1 of 5 | 5 of 5 |
| [rag-retrieval-eval](skills/rag-retrieval-eval/heldout/RESULTS.md) | 5 of 6 | 2 of 4 | 3 of 4 (round 3: 3 of 5 before, 5 of 5 after) |
| [prd-launch-brief](skills/prd-launch-brief/heldout/RESULTS.md) | 4 of 7 | 1 of 5 | 1 of 5 (round 3: 2 of 8 before, 8 of 8 after) |
| **All six** | **25 of 41** | **10 of 29** | **24 of 29** |

**What changed.** Round 1 found four silent wrong answers: a contract quote that contradicted the extracted notice
period, a cost log row with more cached tokens than input tokens (priced too low), success written as Y (counted as
a failure), and retrieval labels in a different case from the run's ids (every metric 0). All four are fixed, and the
fixes follow one rule: when a script cannot be sure, it says so instead of returning a confident number. The contract
check now reads the number and unit in each quote and flags "three months" against a field of 90 days rather than
guessing. The cost script stops on a success value it cannot place. The retrieval script reports every id it matched
by ignoring case, and warns when no run id appears in the labels. The CSV reader shared by 13 scripts now drops
currency marks (Rs., INR, a rupee sign), and skips blank rows and repeated header rows.

**What the second round shows.** The fixes carried over to new files for four skills. They did not for the PRD lint:
it read bold-text headings, but not plain lines ending in a colon or underlined headings, and it accepted Current but
not Today as a baseline column. Those fixes were too literal. The retrieval script did not report a document labelled
twice with different relevance.

**Third round for those two.** New files were written and pushed first (PRD lint 2 of 8, retrieval 3 of 5), then
fixed. The PRD lint now reads headings by their shape: a short line standing alone that names a PRD section counts,
whether it ends in a colon, is in capitals, is numbered, has an icon in front or is underlined; and it judges metric
columns by meaning, so Now, As-is and Today all count as a baseline. The retrieval script now reports conflicting
labels and scores them with the higher grade, and stops on a grade written as text. After the fixes: 8 of 8 and 5 of 5.

**New skills, held out from the start.** The three skills added after this test (GST input credit, supplier
quotes, personal data check) each had a held-out set written and committed before the script was run on it:

| Skill | First run | Round 2, first run |
|---|---|---|
| [gst-itc-reconciliation](skills/gst-itc-reconciliation/heldout/RESULTS.md) | 7 of 7 | 3 of 3 |
| [rfq-bid-comparison](skills/rfq-bid-comparison/heldout/RESULTS.md) | 8 of 8 | 3 of 3 |
| [pii-exposure-check](skills/pii-exposure-check/heldout/RESULTS.md) | 8 of 8 | 3 of 3 |

All passing on the first run says less than it seems: the same person wrote the scripts and these files, so the
files test the traps the scripts were built for. The real test is a second round from real exports. Round 2 for
these three (lower-case GSTINs, amounts with rupee signs, units in capitals, day-first dates, phone numbers with
dashes) also passed with no fixes. One of its files was corrected before it was run against any fix: it had turned a
landline into a mobile-shaped number, which the sample-number test caught.

**Six more skills, the same way.** Rounds 1 and 2 for six more skills were written and pushed together, before
any fix. Fixes were made from round 1 only, and round 2 measures them. Where misses were left, a round 3 was
written and pushed before the next fixes:

| Skill | Round 1, before | Round 2, before | Round 2, after fixes | Round 3, before | Round 3, after fixes |
|---|---|---|---|---|---|
| [support-ticket-triage](skills/support-ticket-triage/heldout/RESULTS.md) | 1 of 5 | 2 of 4 | 4 of 4 | - | - |
| [pipeline-review](skills/pipeline-review/heldout/RESULTS.md) | 3 of 5 | 1 of 4 | 2 of 4 | 0 of 3 | 3 of 3 |
| [vendor-onboarding-checks](skills/vendor-onboarding-checks/heldout/RESULTS.md) | 5 of 5 | 1 of 4 | 1 of 4 | 1 of 3 | 3 of 3 |
| [collections-prioritiser](skills/collections-prioritiser/heldout/RESULTS.md) | 5 of 5 | 1 of 4 | 1 of 4 | 0 of 3 | 3 of 3 |
| [bank-statement-underwriting](skills/bank-statement-underwriting/heldout/RESULTS.md) | 3 of 5 | 3 of 4 | 3 of 4 | 0 of 2 | 1 of 2 |
| [expense-claim-audit](skills/expense-claim-audit/heldout/RESULTS.md) | 3 of 5 | 2 of 4 | 3 of 4 | 0 of 2 | 0 of 2 |
| **All six** | **20 of 29** | **10 of 24** | **14 of 24** | **1 of 13** | **10 of 13** |

A round 4 for the two that still had misses, written and pushed before the fixes: the expense audit went from 1 of 5
to 4 of 5, and bank statements from 2 of 3 to 3 of 3. The expense audit now compares merchants without words like
The, Pvt and Ltd (and still tells two different hotels apart), and queries any grade the policy does not know
instead of skipping the limit. Its one miss fails safe: Grade 2 is queried as an unknown grade, not approved.
Bank statements now skip a block of totals below the transactions, and still stop on a transaction with an
impossible date, because skipping it could change the income.

**The skills inside the chained workflows.** Customer health, access review, commissions, incident postmortem and
SOC 2 evidence went through the same steps: rounds 1 and 2 pushed before any fix, fixes from round 1, then a round 3
pushed before the fixes from round 2.

| Skill | Round 1, before | Round 2, before | Round 2, after round 1 fixes | Round 3, before | Round 3, after round 2 fixes |
|---|---|---|---|---|---|
| [customer-health-score](skills/customer-health-score/heldout/RESULTS.md) | 3 of 4 | 1 of 3 | 1 of 3 | 0 of 2 | 2 of 2 |
| [access-review](skills/access-review/heldout/RESULTS.md) | 1 of 4 | 1 of 3 | 1 of 3 | 0 of 2 | 2 of 2 |
| [sales-commission-calc](skills/sales-commission-calc/heldout/RESULTS.md) | 2 of 4 | 1 of 3 | 1 of 3 | 0 of 2 | 2 of 2 |
| [incident-postmortem](skills/incident-postmortem/heldout/RESULTS.md) | 2 of 4 | 1 of 3 | 1 of 3 | 1 of 2 | 2 of 2 |
| [soc2-evidence-check](skills/soc2-evidence-check/heldout/RESULTS.md) | 2 of 4 | 0 of 3 | 0 of 3 | 0 of 3 | 2 of 3 |
| **All five** | **10 of 20** | **4 of 15** | **4 of 15** | **1 of 11** | **10 of 11** |

Round 2 did not move at all after the round 1 fixes, because its slips were different ones: fixes made for one
spelling did not cover the next. The round 2 fixes were broader (word lists for leavers and deploys, names compared
ignoring case, punctuation and spacing, amounts like 48 lakh stopped with a clear error), and round 3 shows them
holding. Those word lists were written by the same person who wrote round 3, so round 3 is new files rather than a
blind test. The SOC 2 check had one crash (a day-first date), now a one-line error. Its remaining miss fails safe:
"Signed off" is reported as not approved.

**The last eleven skills, with shared readers.** By now the same causes kept coming back in every skill, so the
readers became one shared, tested file, [`shared/_messy.py`](shared/_messy.py): names and codes compared ignoring
case and spacing, day-first dates and month names, times like 6:00 AM, amounts with commas, currency marks and
brackets, percent signs, yes and no written as words, labels written another way, and files with a byte-order mark,
Windows line ends, blank rows or code fences. It reads a value only when the way it is written leaves one meaning, and
otherwise stops with a one-line error naming the value. A Claude Code plugin installs each skill on its own, so each
skill carries an identical copy, and a test fails if any copy drifts from the shared one.

Rounds 1 and 2 for the remaining eleven skills were written and pushed together, before any change. The fixes then
used both rounds, so both now count as seen. Round 3, with new slips, was written after the fixes and run once, with
nothing fixed since:

| Skill | Round 1, before | Round 2, before | Rounds 1 and 2, after fixes | Round 3, run once |
|---|---|---|---|---|
| [financial-ratio-review](skills/financial-ratio-review/heldout/RESULTS.md) | 3 of 3 | 1 of 2 | 5 of 5 | 2 of 2 |
| [supply-chain-exceptions](skills/supply-chain-exceptions/heldout/RESULTS.md) | 2 of 3 | 2 of 2 | 5 of 5 | 1 of 2 |
| [cloud-cost-review](skills/cloud-cost-review/heldout/RESULTS.md) | 2 of 3 | 1 of 2 | 5 of 5 | 2 of 2 |
| [data-quality-contract](skills/data-quality-contract/heldout/RESULTS.md) | 2 of 3 | 0 of 2 | 5 of 5 | 2 of 2 |
| [workforce-roster-check](skills/workforce-roster-check/heldout/RESULTS.md) | 0 of 3 | 1 of 2 | 5 of 5 | 2 of 2 |
| [demand-forecast-backtest](skills/demand-forecast-backtest/heldout/RESULTS.md) | 1 of 3 | 2 of 2 | 5 of 5 | 2 of 2 |
| [kyc-file-review](skills/kyc-file-review/heldout/RESULTS.md) | 1 of 3 | 1 of 2 | 5 of 5 | 2 of 2 |
| [metric-definition-check](skills/metric-definition-check/heldout/RESULTS.md) | 1 of 3 | 2 of 2 | 5 of 5 | 2 of 2 |
| [ab-test-readout](skills/ab-test-readout/heldout/RESULTS.md) | 0 of 3 | 0 of 2 | 5 of 5 | 2 of 2 |
| [release-notes-writer](skills/release-notes-writer/heldout/RESULTS.md) | 1 of 3 | 2 of 2 | 5 of 5 | 0 of 2 |
| [feedback-theme-coding](skills/feedback-theme-coding/heldout/RESULTS.md) | 1 of 3 | 0 of 2 | 5 of 5 | 2 of 2 |
| **All eleven** | **14 of 33** | **12 of 22** | **55 of 55** | **19 of 22** |

Each case rewrites the skill's clean example the way exports arrive, without changing what it says, so the expected
answer is the clean answer. Of the three round 3 misses, two fail safe: a scan time written 27/12/2026 18:00 stops
the supply chain run with an error naming the shipment, and a note marker written Release-note: leaves the PR on the
list of notes to ask for. One would mislead: PR labels written with a prefix (type: bug) put two breaking changes
under Improved. Because a hidden breaking change is the costly kind, it was fixed next: a round 4 of three new
exports (kind/bug, emoji labels, Release-Note -) was pushed first at 0 of 3, and release notes now read labels by
meaning, 3 of 3 after the fix. [What messy files taught us](MESSY_FILES.md) pulls the lessons from
all of these rounds together.

**A blind round, written by someone who had not seen the scripts.** Every round above was written by the same
person who wrote the scripts. So for the three AI PM skills and the five older skills trusted least, a separate helper
read only each skill's SKILL.md, references, examples and example output, never its code, and wrote 39 new cases.
They were pushed before any script ran on them, and the first run is recorded as it came out:

| Skill | Blind round, first run | What it found |
|---|---|---|
| [agent-autonomy-policy](skills/agent-autonomy-policy/heldout/RESULTS.md) | 2 of 5 | Exit code not documented (all three misses) |
| [ai-incident-review](skills/ai-incident-review/heldout/RESULTS.md) | 0 of 5 | Exit code not documented; one finding quoted another person's email in full |
| [ai-build-buy-wait](skills/ai-build-buy-wait/heldout/RESULTS.md) | 4 of 5 | A 4% lead not called a close call when the top option failed a requirement |
| [gst-itc-reconciliation](skills/gst-itc-reconciliation/heldout/RESULTS.md) | 4 of 4 | - |
| [rfq-bid-comparison](skills/rfq-bid-comparison/heldout/RESULTS.md) | 4 of 5 | A per-dozen quote costed at 83.33 dozen, not 84 whole dozen |
| [pii-exposure-check](skills/pii-exposure-check/heldout/RESULTS.md) | 5 of 5 | - |
| [contract-obligations](skills/contract-obligations/heldout/RESULTS.md) | 5 of 5 | - |
| [sales-commission-calc](skills/sales-commission-calc/heldout/RESULTS.md) | 4 of 5 | A deal closed before the period dropped without a word |
| **All eight** | **28 of 39** | |

Eight of the eleven failed cases failed on one documentation gap: the two scripts exit 1 when they find something
serious, and their SKILL.md did not say so. The SKILL.md files now state their exit codes, and those eight checks were
corrected, which each RESULTS.md records. Four real bugs were also found (one in a case that also failed on the exit
code), and all four are fixed: the masked quote, the close call, whole dozens,
and the pre-period deal, which now shows as an exception to check against an earlier statement.

**Limits.** Round 2 was written by the same person who then wrote the fixes, before writing them. They are new files,
not a blind test. Seven expected results were corrected because the case itself was wrong (an invoice above the
auto-approve limit expected to approve, a mistyped total, checks that matched a run's name), and each RESULTS.md says
which. Run them with `python3 harness/heldout_eval.py`.

### gst-itc-reconciliation

**Before:** the books show 1,11,050 of input tax credit and the portal's GSTR-2B shows 79,550. Someone matches invoice numbers by eye in a spreadsheet and claims what looks close.

**After:** one command sorts every invoice. On the example, 32,400 is claimable now (including the lower amount on an invoice billed at 21,600 but filed at 18,000), 25,200 needs a supplier to file or correct, 37,250 needs review and is not claimed (a transposed invoice number, a GSTIN that fails its check digit), and 16,200 is past the claim window in the policy file. It never counts a probable match as claimable.

**Held-out messy inputs:** 7 of 7 on the first run, written before the script was run on them; the same person wrote both, so it is not a blind test. See [heldout/RESULTS.md](skills/gst-itc-reconciliation/heldout/RESULTS.md).

### rfq-bid-comparison

**Before:** four suppliers quote safety gear per piece, per box of 100, per dozen, per pair and in dollars. The buyer picks the lowest number on the sheet.

**After:** every quote is turned into the quantity asked for, with freight, minimum orders and payment terms. On the example, Apex Industrial Supply is cheapest at INR 2,78,000 landed. GlobalGuard looks cheap per piece but misses the need date and lifts helmets to a 500-piece minimum. Metro Hygiene quoted gloves per pair, which the script will not convert without a pack size, so it is listed with the question to ask rather than ranked.

**Held-out messy inputs:** 8 of 8 on the first run, written before the script was run on them; the same person wrote both, so it is not a blind test. See [heldout/RESULTS.md](skills/rfq-bid-comparison/heldout/RESULTS.md).

### pii-exposure-check

**Before:** someone pastes a support export into an AI tool to find complaint themes. An agent's note in row 2 holds a customer's Aadhaar number, and a complaint holds a full card number.

**After:** the check says **do not share** for an AI model, names the two columns, and lists three emails, two mobile numbers and a PAN that could go once masked. A 12-digit order id that happens to pass the Aadhaar check digit is reported as possible, for a person to look at, not as certain. It never prints a full value.

**Held-out messy inputs:** 8 of 8 on the first run, written before the script was run on them; the same person wrote both, so it is not a blind test. See [heldout/RESULTS.md](skills/pii-exposure-check/heldout/RESULTS.md).

### agent-autonomy-policy

**Before:** a support agent is getting ten tools, from tagging tickets to refunds and sharing KYC documents with a courier. The team argues each one in a meeting, and the answer depends on who is in the room.

**After:** one command gives every action a level from the cost of a mistake and whether it can be undone, then holds it at approval until tests show it rarely goes wrong. On the example, tagging tickets runs alone, summaries and delivery changes run alone with logging, refunds and credits need approval each time (their errors could move 19,200 and 13,500 a month if unchecked), an address update waits for tested cases, and sharing KYC documents with a courier is never left to the agent. Anything it can't place, such as an unknown audience, is read as the riskier option and said.

**Held-out messy inputs:** 5 of 5 on the first run. The files were written from the specification and pushed before the script existed; the same person then wrote the script, so it is not a blind test. See [heldout/RESULTS.md](skills/agent-autonomy-policy/heldout/RESULTS.md).

### ai-incident-review

**Before:** customers say the support bot told them their refunds went through. Someone reads a few dozen conversations by hand and guesses at the cause.

**After:** one command reads every conversation with its tool calls. On the example of 8 conversations, 5 are affected: a refund the bot called done after the refund call timed out, a ₹500 credit no tool gave, an address it said it updated with no call at all, a failed slot change the customer was never told about, and another customer's email and number read out. It groups these into causes (the reply step does not read the tool's result; the model states outcomes no tool produced), gives the fix for each, and counts 2,399 of money at risk. A sentence that says it couldn't do something is not read as a claim.

**Held-out messy inputs:** 5 of 5 on the first run. The files were written from the specification and pushed before the script existed; the same person then wrote the script, so it is not a blind test. See [heldout/RESULTS.md](skills/ai-incident-review/heldout/RESULTS.md).

### ai-build-buy-wait

**Before:** a team argues building a support triage copilot against a vendor's tool from one slide each, and nobody prices waiting for costs to fall.

**After:** one command puts build, buy and wait on the same volume, value per task and costs from launch, with quality, data residency and the launch deadline as gates. On the example, waiting six months for a cheaper vendor price is worth 7.21 million over two years, buying now 7.03 million and building 6.60 million. It says that is a close call under 5%, that the feature is marked differentiating so a bought tool is open to competitors, and that building pays more above about 46,800 tickets a month (40,000 today). A blank figure stops the run instead of being read as free.

**Held-out messy inputs:** 5 of 5 on the first run. The files were written from the specification and pushed before the script existed; the same person then wrote the script, so it is not a blind test. See [heldout/RESULTS.md](skills/ai-build-buy-wait/heldout/RESULTS.md).

## Measure the lift: with skill vs without

`harness/skill_eval.py` runs each case in [harness/eval_cases.json](harness/eval_cases.json)
twice on the same model:

- **baseline:** the task and the data in the prompt, no tools;
- **skill:** the same, plus what an agent gives the model: the list of
  installed skills and tools to load a skill, read its files and run its
  scripts. The model decides on its own whether to use a skill.

Some checks test the house format a skill defines (for example the eval-set
schema). That is part of what a skill is for: the same answer, in the shape
the team's tools expect.

Answers are scored by fixed checks, not by a judge model: numbers within a
tolerance (FOIR, max EMI, cash share), required findings (bounces, the large
credit, who to page), label accuracy against a reference, and the PRD lint
score of the draft.

```bash
cp .env.example .env        # add OPENROUTER_API_KEY (or DEEPSEEK_API_KEY)
python3 harness/skill_eval.py                                  # model from .env
python3 harness/skill_eval.py --model anthropic/claude-sonnet-4.5 --repeats 3
python3 harness/skill_eval.py --provider mock                  # no key: tests the plumbing
```

It works with any OpenAI-compatible API that supports tool calls (OpenRouter,
DeepSeek). Results are saved to `eval_results/` as JSON and a Markdown table.
Model IDs follow OpenRouter's naming; check their model list if one is refused.

## Does the right skill fire?

A skill helps only if the agent loads it for the right request and leaves it
alone otherwise, and the agent decides from the description alone.
`harness/trigger_cases.jsonl` holds 126 held-out requests, written in users'
own words after the descriptions and never used to tune them:

- **110 that should fire a skill:** three for each skill, plus eight written to
  sit between two neighbouring skills, such as an AI assistant's bad week against
  a system outage, or a PRD section on agent approvals against the PRD itself.
- **16 near misses that should fire none:** for example, "What does SOC 2
  stand for?" or "Explain the difference between a P&L and a balance sheet".

```bash
python3 harness/trigger_eval.py --provider openrouter   # needs OPENROUTER_API_KEY in .env
python3 harness/trigger_eval.py --provider mock         # offline keyword baseline
```

The report gives:

- accuracy;
- how often a skill fires when none should;
- how often the right skill is missed or the wrong one picked;
- recall and precision per skill;
- the most common confusions.

**Overlaps.** With 34 skills, the descriptions that share the most words were
compared pair by pair (access review and SOC 2 evidence, cloud cost and LLM
cost, incident postmortem and AI incident review, PRD and the three AI PM
skills, pipeline and commissions, personal data and vendor checks). Each
description now ends by naming its neighbour and when to use it instead.

**Baseline without a model:** plain keyword matching between request and
description scores 77% accuracy. It fires a skill on 44% of the near misses,
which is the gap a model should close. It cannot read "use the other skill
for this", so the new pointers to neighbours moved it from 78% to 77%: they add
the neighbour's words. Whether they help a model is for the live run to show. No live model has been run on this set
yet. Once a run is used to change a description, the set is no longer held
out, so add fresh requests before you measure again.

## PM notes: when is a skill the right tool?

| Use | When | Example here |
|---|---|---|
| A prompt | One-off task, judgement only, nothing to reuse | "Summarise this ticket" |
| A tool (API / MCP) | The agent needs live data or to change something in another system | Pulling the statement from a bank API |
| A skill | A repeatable procedure with house rules, and some steps that must be exact every time | All skills here |

Design choices that matter for enterprise use:

- **Split judgement from arithmetic.** The model labels tickets; a script runs
  the SLA clock. The model writes the credit memo; a script computes FOIR. That
  keeps numbers auditable and makes the model's part small enough to evaluate.
- **Policy lives in a file, not in the prompt.** `policy.json` and
  `sla_policy.json` are what a risk or support lead would change. The agent is
  told not to edit them to make something pass.
- **Progressive disclosure.** Only the name and description sit in context all
  the time (about 100 tokens per skill). Templates and rule books load only
  when the task needs them.
- **The agent never makes the final call.** The underwriting skill outputs
  "refer to credit officer", never "approve". The PRD lint says its score is
  completeness, not approval.
- **Every skill ships with tests.** Golden outputs catch any change in
  behaviour; edge cases (holidays, weekends, 24x7 tiers, bounce reversals) have
  their own tests.

## What is and is not tested

- **Tested here (494 tests, no network):** every script on every example
  against saved output; every workflow's decisions; every CSV example again as a messy export (title-case
  headers with spaces, a BOM with Windows line endings, numbers with thousands
  separators) that must give the same result; day-first and timestamped dates
  for the eight date-reading skills; empty, header-only and broken files for the
  eleven most used skills, which must fail with a one-line reason and never crash; edge cases per skill (SLA clocks across weekends and
  holidays, stock-out projection, cumulative invoice billing, GSTIN check
  digits, statistics against textbook values, anomaly baselines, time zones in
  incident timelines, data-contract rules); the format validator, including
  that it rejects a bad skill; the eval harness end to end with a mock model; and that the held-out messy-input results recorded for six featured skills still match what the scripts do (24 of 29 on the second round of the first six, see above).
- **Not yet run with a live model:** the model's own part (labelling tickets,
  writing memos and PRDs, extracting contract terms, writing eval cases and
  SQL). `harness/skill_eval.py` has 30 cases ready for any OpenAI-compatible
  API; results will be published here once run.
- All data in `examples/` is synthetic. Names, companies and amounts are made up.

## About the sample data

Every name, company, invoice and amount in the examples, workflows and held-out files is made up. For the
identifiers a checker has to recognise:

| Identifier | What the samples use | Can it belong to someone? |
|---|---|---|
| Email | Addresses at `example.com`, `example.org` and `example.net`, reserved for documentation (RFC 2606) | No |
| Payment card | 4111 1111 1111 1111 and 5555 5555 5555 4444, widely published test numbers that are not issued to cardholders | No |
| Aadhaar | UIDAI's published test numbers (999941057058, 999971658847); the "fails the check" cases use numbers that fail the Verhoeff check digit | No |
| PAN | Obviously patterned: the ZZZ series with counter digits and a final Z (ZZZCN0002Z), keeping the holder-type and name letters the checks test | Very unlikely; India has no reserved test range, so not guaranteed |
| GSTIN | Those PANs inside a GSTIN with a correct check digit where a valid one is needed; the "invalid" cases fail the check digit, so they cannot be issued | Valid ones: very unlikely, not guaranteed. Invalid ones: no |
| Udyam number | District code 00 and serial numbers 0000001 to 0000004 | Very unlikely, not guaranteed |
| Mobile number | Patterned numbers 90000 00001 and 90000 00002, used only where the check needs a valid mobile format | Not guaranteed: no range is reserved for fiction |
| IFSC | Real-format branch codes; branch codes are public and identify a bank branch, not a person | Branch codes may be real; the account numbers next to them are made up |

None of the values was copied from a real record, and none of the "not guaranteed" ones should be looked up or
used outside these tests. This covers the `agent_skills/` folder; the other folders in this repository are checked
by their own READMEs.

## Layout

```
agent_skills/
├── MESSY_FILES.md                what the held-out messy files taught: shared causes, before and after, what fails safe
├── skills/
│   ├── bank-statement-underwriting/  SKILL.md, scripts/, references/, assets/policy.json, examples/
│   ├── support-ticket-triage/        SKILL.md, scripts/, references/taxonomy.md, assets/sla_policy.json, examples/
│   ├── supply-chain-exceptions/      SKILL.md, scripts/exceptions.py, references/exception_playbook.md, assets/thresholds.json, examples/
│   ├── prd-launch-brief/             SKILL.md, scripts/prd_lint.py, assets/ templates, references/, examples/, heldout/
│   ├── invoice-three-way-match/      SKILL.md, scripts/match.py, references/exception_codes.md, assets/match_policy.json, examples/, heldout/
│   ├── contract-obligations/         SKILL.md, scripts/obligations.py, references/extraction_schema.md, examples/contracts/, heldout/
│   ├── metric-definition-check/      SKILL.md, scripts/check_metric.py, references/metric_pitfalls.md, assets/metrics.json, examples/fixture/
│   ├── ab-test-readout/              SKILL.md, scripts/readout.py, references/reading_experiments.md, examples/
│   ├── vendor-onboarding-checks/     SKILL.md, scripts/check_vendors.py, references/identifier_rules.md, assets/reference_data.json, examples/
│   ├── pipeline-review/              SKILL.md, scripts/pipeline.py, references/forecast_hygiene.md, assets/stages.json, examples/
│   ├── cloud-cost-review/            SKILL.md, scripts/cost_review.py, references/finops_playbook.md, assets/thresholds.json, examples/
│   ├── incident-postmortem/          SKILL.md, scripts/timeline.py, references/blameless_guide.md, assets/ (SLO, template), examples/
│   ├── data-quality-contract/        SKILL.md, scripts/dq.py, references/contract_guide.md, examples/ (data, contract, customer table)
│   ├── customer-health-score/        SKILL.md, scripts/health.py, references/scoring_and_plays.md, assets/health_model.json, examples/
│   ├── llm-cost-latency/             SKILL.md, scripts/llm_costs.py, references/cost_levers.md, assets/prices.example.json, examples/, heldout/
│   ├── release-notes-writer/         SKILL.md, scripts/release_notes.py, references/style_guide.md, examples/
│   ├── workforce-roster-check/       SKILL.md, scripts/roster.py, references/rules_and_fixes.md, assets/rules.json, examples/
│   ├── kyc-file-review/              SKILL.md, scripts/kyc_review.py, references/kyc_notes.md, assets/requirements.json, examples/
│   ├── expense-claim-audit/          SKILL.md, scripts/audit.py, references/audit_guide.md, assets/expense_policy.json, examples/
│   ├── collections-prioritiser/      SKILL.md, scripts/ar_worklist.py, references/collections_playbook.md, assets/collections_policy.json, examples/
│   ├── soc2-evidence-check/          SKILL.md, scripts/evidence_check.py, references/auditor_expectations.md, assets/controls.json, examples/
│   ├── demand-forecast-backtest/     SKILL.md, scripts/backtest.py, references/reading_a_backtest.md, assets/backtest_policy.json, examples/
│   ├── rag-retrieval-eval/           SKILL.md, scripts/retrieval_eval.py, references/retrieval_metrics.md, examples/, heldout/
│   ├── access-review/                SKILL.md, scripts/access_review.py, references/review_guide.md, assets/access_policy.json, examples/
│   ├── feedback-theme-coding/        SKILL.md, scripts/themes.py, references/coding_guide.md, examples/
│   ├── eval-case-writer/             SKILL.md, scripts/check_eval_set.py, scripts/score_outputs.py, references/, examples/, heldout/
│   ├── gst-itc-reconciliation/       SKILL.md, scripts/itc_recon.py, references/reading_the_recon.md, assets/recon_policy.json, examples/, heldout/
│   ├── rfq-bid-comparison/           SKILL.md, scripts/compare_quotes.py, references/bid_review.md, assets/ (policy, example rates), examples/, heldout/
│   ├── pii-exposure-check/           SKILL.md, scripts/pii_scan.py, references/what_to_do.md, assets/sharing_policy.json, examples/, heldout/
│   ├── agent-autonomy-policy/        SKILL.md, scripts/autonomy.py, references/levels.md, assets/autonomy_policy.json, examples/
│   ├── ai-incident-review/           SKILL.md, scripts/incident_review.py, references/findings.md, assets/incident_catalogue.json, examples/
│   ├── ai-build-buy-wait/            SKILL.md, scripts/build_buy_wait.py, references/method.md, examples/
│   └── sales-commission-calc/        SKILL.md, scripts/commissions.py, references/statement_review.md, assets/comp_plan.json, examples/
├── workflows/                    skills chained into one job: weekly-payment-run, account-review, ai-launch-readiness, agent-rollout-review, audit-readiness, sales-quarter-close, outage-follow-up
├── harness/   validate_skills.py, run_examples.py, skill_eval.py, eval_cases.json, trigger_eval.py, trigger_cases.jsonl, heldout_eval.py, sync_messy.py, examples.json, make_fixtures.py
├── shared/    _messy.py: the shared readers for messy files (each skill that uses them carries a checked copy)
├── tests/     test_skills.py, test_messy_helpers.py, test_messy_inputs.py, test_awkward_inputs.py, test_workflows.py, test_plugins.py, golden/
├── install.sh
├── .env.example
└── requirements-dev.txt
```

## Roadmap

- Publish with/without-skill results for two or three models in this README.

## License

MIT
