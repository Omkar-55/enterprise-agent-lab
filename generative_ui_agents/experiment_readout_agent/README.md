# Experiment readout agent (A2UI)

An A/B test turned into a decision screen a product team can act on. Ask "read out the checkout test" and the agent runs the checks a careful analyst runs before looking at the headline number: is the traffic split what was planned (sample ratio mismatch), has the test reached its planned size (or would deciding now be peeking), and are the guardrails inside their margins at the worst end of their intervals. Then it gives a decision (ship, ship with a watch, keep running, stop, or don't trust this result), the primary metric with its 95% interval, revenue, segments marked as clues, an interval chart, and a readout draft for the product review. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`; all the maths is plain code.

> Demo only. The experiments, products and numbers are invented. Nothing is sent.

![The one-page checkout test: Ship B with a watch, conversion up 0.70 points, page load p95 can't be ruled out as worse than its margin](docs/screenshot.png)

*The checkout test: conversion is clearly up, but the page-load guardrail can't be ruled out as harmed, so the decision is "ship with a watch". Captured from the running app in mock mode, without a model.*

![Checkout readout, guardrails, interval chart, the pricing test failing its sample-ratio check, and "can we ship the new row now?"](docs/demo.gif)

## The problem

Most A/B test mistakes aren't maths mistakes; they're skipped checks. Someone ships on a p-value from day four of a fourteen-day test. A broken assignment sends 52% of users to one arm and nobody notices, so every metric is wrong. A conversion win hides a worse page load, or a slice ("it's even better on mobile!") gets reported as if it were a result. Analysts catch these, but the readout reaches the product review as a slide with one number on it.

**Users:** product managers and product leads (primary), growth and analytics teams.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Ask for a readout | Decision badge and card, KPI tiles (conversion, difference with interval, p-value, users per arm and day) | `createSurface`; the badge tone follows the decision |
| Metrics | Primary metric and revenue per user, each with a 95% interval and p | `DataTable` |
| Guardrails | Each guardrail with its allowed margin, its worst case, and a verdict | `DataTable` |
| Checks | Sample ratio, sample size, the segment caution, the guardrail rule | Data-bound `List` |
| Segments | Slices with their intervals, labelled as clues | `DataTable` |
| Interval chart | Every interval against zero | `VegaChart` (official catalog) |
| Readout draft | The decision and the numbers for the product review (not sent) | `Text` |
| Questions | "Can we ship it now?" explains peeking with this test's numbers; "is it better on mobile?" explains why a slice isn't a result | Message, read by rules or a model |

## The rules (`stats.py`)

| Check | Rule |
|---|---|
| Sample ratio | Chi-square against the planned split; p below 0.001 means "don't trust this result", whatever the metrics say |
| Guardrails | A guardrail worse than its margin (whole interval past it) stops the test; one that can't be ruled out turns "ship" into "ship with a watch" |
| Sample size | Before the planned users per arm are reached, the decision is "keep running", with the interval it would shrink to |
| Primary metric | At full size: interval above zero, ship; below zero, keep A; across zero, no detectable effect |
| Segments | Never decide anything; shown with their own intervals and a caution |

The three experiments show three different answers: the one-page checkout (ship with a watch: page load can't be ruled out), the annual-plan pricing page (don't trust: 16,420 vs 14,980 users on a 50/50 split), and the "buy it again" row (keep running: p = 0.023 on day 4 of 14 is peeking).

## Architecture

```mermaid
flowchart LR
    Q[Question] --> I{Rules or model} --> E[Experiment and intent<br/>from a fixed list]
    E --> S[stats.py: sample ratio, size, guardrails,<br/>intervals, decision]
    S --> U[Readout surface<br/>decision, metrics, checks, segments, chart, draft]
    S --> R[Reply: the decision, or why not yet]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Which test and what's asked | Model (or rules), checked | It can only pick from the experiments and intents that exist |
| The numbers and the checks | `stats.py` | Plain, tested maths; the same answer every time |
| Ship or not | The product team | The readout is a recommendation with its reasons |
| Margins and planned size | Set before the test | Changing them after seeing results is how tests get gamed |

## Run it

```bash
cd generative_ui_agents/experiment_readout_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8124
```

Open http://localhost:8124 and click **Checkout test**. Look at **Guardrails** and **Interval chart**, then press **Annual plan shown first** to see a sample-ratio failure, and click **Ship the new row now?** to see why day 4 is too early.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

5 tests: the statistics against hand calculations (interval, pooled test, chi-square), the decision rules for all three experiments, a harmed guardrail stopping a test that wins on conversion, the question reader (including a model naming an experiment that doesn't exist), and the full flow over HTTP.

**Not tested:** this hasn't run against a live model yet, so the eval above is the rules only. The guardrail for page load uses a fixed 2% standard error as a stand-in for a proper estimate from raw timings; a real build would read per-user data from the experiment platform and use its variance estimates.

## Eval

```bash
python eval_questions.py            # rules, no key needed
python eval_questions.py --model    # the model reader from your .env, with its checks
```

How well a product manager's question is placed: which experiment, and whether it asks for a readout, an early decision ("can we ship it now?"), a segment, or the list. The mistake that matters is the wrong experiment read out, or an early-decision question answered with a plain readout, without anyone noticing. A question the reader can't place gets "Which experiment?", so it counts as "to a person".

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| Practice (18 cases) | 18 | 1 | 0 |
| Held out, frozen (12 cases, run once) | 6 | 4 | 3 |

"To a person" counts every question sent back, including "thanks", where asking "Which experiment?" is the right answer; that one is also among the 6 right. So of the 12: 6 right, 3 sent back that could have been answered, and 3 answered wrongly with nobody asked.

The practice set found one gap ("do we have enough data to decide?" wasn't read as an early decision), now fixed. The held-out set was written after that and run once (it was committed together with that fix, so the history can't show the order). Three questions about the "reorder" or "home row" test, or "let's just go with it", didn't name the test in the words the rules know, so they went back to the person. Three were answered wrongly with nobody asked: two segment questions ("first-time buyers", "on Android") and "Can we wrap up the pricing test this week?" got the plain readout. In each of those the screen still shows the decision, the checks and the Segments tab, so the person isn't misled about the result, but they don't get the specific answer they asked for. All are left unfixed so the number stays honest. They're the case for the model reader, which picks from the same fixed list of experiments and questions.

### The shared check for words that flip the meaning

Every unreviewed miss above had the same shape: the reader found the right nouns and a verb, and missed a word that changed what was meant ("except", "what if", "don't", "will", a filter it doesn't know). [`a2ui_kit/guard.py`](../a2ui_kit/guard.py) now looks for those words before a reading is acted on, in front of both the rules and the model reader; when it finds one, nothing changes and the person is asked to say it as one plain instruction. The aim is fewer wrong changes with nobody asked, at the cost of a few more questions.

| Set | Without the check | With the check |
|---|---|---|
| Fresh round 1 (10 cases, written and pushed before the check existed) | 4 right, 5 wrong and unreviewed | 6 right, 1 |
| Fresh round 2 (8 cases, written after the check was written; pushed before the check was pushed or run; run once) | 7 right, 1 | 6 right, 1 |

Round 1 was written by the same author before the check, so it isn't blind: the check's words were chosen knowing the kinds of miss it holds. Round 2 is the honest number. On the frozen held-out set above, with the check: 5 of 12, 1 wrong and unreviewed ("wrap up this week"); "Annual-first pricing: ship or not?" is now asked about instead of answered. What it costs and what it misses: "Is the pricing test still worth running or not?" is now asked about instead of answered, and "How did the checkout test do in Mumbai?" still gets the whole test, because Mumbai isn't a word the check knows. Those are left as they are.

### Round 3: fixes from the earlier misses, then a new unseen set

On Dec 29 the reader was fixed from the misses above, all of them from sets that had already been run: more of the names people use for each test ("reorder row", "home row", "annual-first"), more ways of asking to stop early ("wrap up this week", "flip it on for everyone", "planned sample size", "before the test finishes"), and more segment words ("first-time buyers", "repeat customers"). Two changes to the check: for "can we stop early?" a negation or a what-if asks the same question ("We can't call it yet, can we?", "What if we ended it today?"), so only exceptions and filters stop it there; and "or not" no longer counts as a negation. A place the data has no slice for ("in Mumbai", "for users in Pune") is now asked about.

A new set of 10 (`eval/fresh3.jsonl`) was written in the same step as the fixes, before the fixed rules were run on it, and then run once. It was committed together with the fixes, so the git history can't show that order; and it was written by the same author who wrote the fixes, so it isn't blind.

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| Fresh round 3 (10 cases, written with the fixes before they were run on it, committed together; run once) | 9 | 3 | 0 |
| Frozen held-out set, after the fixes (was 5 of 12) | 11 | 2 | 0 |

The one miss in round 3, "Which A/B tests are running?", went back to the person instead of listing the tests; the list wording was then widened (from "List the experiments", a miss in round 1), which also covers it, so it now passes, but that's no longer an unseen result. The held-out set and rounds 1 and 2 now pass after fixes made from their own misses, so they show the fixes hold, not how the reader does on new questions; round 3's first run is the number to quote. "Any difference on Android?" still goes to a person, because the data has no Android slice.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Decisions made before the planned size | Peeking | Zero |
| Tests with a sample-ratio check before the readout | Broken assignments caught | All |
| Ships later rolled back for a guardrail | Wins that weren't | Down |
| Time from test end to decision | Readouts that wait for an analyst | Same day |

**Risks**

| Risk | Mitigation |
|---|---|
| People treat the badge as the answer | The card says why, the checks are one tab away, and the team still decides |
| Margins set loosely to let things ship | Margins come from the test plan, shown on the guardrail table |
| A segment gets shipped on its own | Segments are labelled as clues on screen and in the reply |
| Many metrics, one looks significant by chance | Only the primary metric drives the decision |

**Eval ideas**

- Replay last year's experiments: how many decisions would the rules have flagged as peeking, mismatched or guardrail-harmed?
- Seeded broken assignments at different ratios: how often is the mismatch caught?
- Readouts with and without the checks tab in front of a product review: do fewer decisions get reversed?

**What I'd build next:** reading results from the experiment platform's API, sequential testing so a test can stop early honestly, CUPED variance reduction, and a pre-registration form that fixes the margins and size before launch.

## Files

| File | Role |
|---|---|
| `stats.py` | Experiments, intervals and tests, guardrails, sample ratio, the decision rules |
| `intake.py` | Rule and model readers for questions |
| `eval_questions.py`, `eval/` | Question-reading eval: practice set and frozen held-out set |
| `agent.py` | Readout surface, replies to "ship now?" and segment questions |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
