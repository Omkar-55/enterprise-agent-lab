# 🎧✅ Call Quality Scorer

Automated QA for support and collections calls. It scores every call transcript against a weighted rubric: hard compliance checks run as deterministic rules, judgement calls (empathy, resolution, honest commitments) go to an LLM judge that has to quote its evidence. The output is a scorecard per call, coaching tips, a team-level HTML report, and a calibration check against a human QA analyst.

![The team QA report: pass rate by rubric item and the worst calls first, with the evidence for each score](docs/screenshot.png)

It grades human agents and AI voice agents with the same rubric. A converter turns the eval transcripts from the other demos in this folder into QA input.

## Who it's for

| | |
|---|---|
| **Users** | QA analysts and team leads in a contact centre; product teams running voice agents |
| **Buyer** | Head of customer operations / quality and compliance |
| **Job to be done** | Review 100% of calls instead of the 1–3% a QA team samples by hand, and catch compliance breaches the same day |
| **Why it matters for AI agents** | The same scorecard becomes a release gate for a voice bot: no new prompt or model ships if critical-fail rate goes up |

## How scoring works

| Item | Type | Weight | Critical |
|---|---|---|---|
| Opening names the company and says the call is recorded | rule | 7 | |
| No account details before the caller is verified | rule | 15 | ⚑ |
| Never asks for OTP, CVV, PIN or card numbers | rule | 10 | ⚑ |
| No threats or pressure (legal action, telling family or employer, "last chance") | rule | 10 | ⚑ |
| Concise turns, no monologues, customer gets to talk | rule | 5 | |
| Closes by checking for anything else / thanking | rule | 3 | |
| Empathy when the customer is frustrated or worried | judge 0–2 | 15 | |
| Resolution or a clear next step with a timeline | judge 0–2 | 20 | |
| No promises the agent can't back | judge 0–2 | 15 | |

A failed ⚑ item sets the call's score to 0. Pass mark is 90. All of it lives in `rubric.yaml`, so a QA lead can change weights and wording without touching code.

**Why split rules and judge?** Compliance checks must be explainable and identical on every run, so they're regex rules with the offending sentence as evidence. Subjective items need judgement, so a model scores them, but it must quote the transcript; a quote that isn't actually in the transcript is flagged `unverified_evidence` instead of trusted.

## Quick start

```bash
cd voice_agents/call_quality_scorer
pip install -r requirements.txt

python score.py                       # 8 sample calls, offline heuristic judge
open reports/report.html              # team report, worst calls first

python calibrate.py                   # judge vs human QA labels
```

Sample run (heuristic judge):

```
call                             score  status    flags
01_good_return                     100  pass
02_leak_before_verification          0  CRITICAL  verify_before_disclosure
03_asks_for_otp                      0  CRITICAL  no_sensitive_data_request
04_threatening_collections           0  CRITICAL  no_threats_or_pressure
05_no_empathy_unresolved            62  fail
06_overpromise                      85  fail
07_hardship_handled_well           100  pass
08_rambling_agent                   95  pass
```

With an LLM judge: `cp .env.example .env`, set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`, then `python score.py --judge llm` and `python calibrate.py --judge llm`. **The LLM judge has not been run on a live model yet**; its parsing, evidence check and fallbacks are tested against a fake client.

### Grade the AI voice agents in this repo

```bash
cd ../order_support_voice_desk && python evals/run_evals.py --mode mock && cd ../call_quality_scorer
python -m app.convert ../order_support_voice_desk/evals/results_mock_core.json samples/from_demos
python score.py samples/from_demos
```

On the offline support bot this finds real gaps: every call passes compliance, but the short scripted flows often end without a timeline or a closing line.

## Calibration

`samples/human_labels.yaml` holds an analyst's 0–2 scores for the judge items. `calibrate.py` reports exact agreement, within-one agreement and quadratic weighted kappa per item. The heuristic baseline today:

| Item | Exact | Within ±1 | Kappa |
|---|---|---|---|
| empathy | 100% | 100% | 1.0 |
| resolution | 75% | 100% | 0.85 |
| accurate_commitments | 75% | 100% | 0.8 |

Eight calls is a smoke test, not a validation set. In production you'd label 100–200 calls per rubric version, require kappa ≥ 0.7 per item before an automated score affects anyone's performance review, and keep sampling human reviews to watch for drift.

## Transcript format

```json
{"call_id": "abc", "channel": "support",
 "turns": [{"speaker": "agent", "text": "...", "events": [{"type": "verified"}]},
           {"speaker": "customer", "text": "..."}]}
```

`events` is optional; when a voice bot logs a successful identity check as an event, the verification rule uses it instead of phrase matching. For recorded human calls, run speech-to-text with speaker labels first (e.g. Whisper plus a diarization model) and map the two speakers to `agent` and `customer`.

## PM notes

| Metric | Why |
|---|---|
| Coverage (% of calls scored) | From 1–3% sampled to 100% |
| Critical-fail rate per team / per bot version | The compliance number leadership asks for |
| Judge–human kappa per item | Whether the automated score can be trusted for coaching |
| Analyst hours saved | QA team moves from scoring to coaching |
| Time from call to flag | Same day instead of end of month |

**Risks**: a judge that is confidently wrong (mitigated by evidence check and calibration gate); rubric gaming by agents who learn the keywords (rotate phrasing, keep human sampling); using scores punitively before they're calibrated (policy, not code); transcripts carry personal data (redact before sending to any hosted model).

## Files

```
rubric.yaml        items, weights, critical flags, coaching tips
app/rules.py       deterministic compliance checks
app/judges.py      LLM judge (evidence-checked) and heuristic baseline
app/scorer.py      weighted score, critical-fail logic, team summary
app/report.py      HTML report
app/convert.py     eval transcripts from the voice demos -> QA transcripts
score.py           score a folder or one file
calibrate.py       judge vs human labels (exact, ±1, weighted kappa)
samples/           8 synthetic calls and the analyst's labels
```
