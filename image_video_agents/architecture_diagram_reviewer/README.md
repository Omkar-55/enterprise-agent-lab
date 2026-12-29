# 🏗️ Architecture diagram reviewer

Give it an architecture diagram: a draw.io or slide export, or a whiteboard photo. The model **reads it into a typed graph** of components, zones, replicas and labelled connections. Then **rules in code** find design risks: a database reachable from the public zone, plain HTTP across a trust boundary, no authentication in front of the services, customer data sent to a third-party LLM with no redaction, single points of failure, and no monitoring. It also redraws the graph as Mermaid, so the reviewer can check what the model read.

![The risk card the agent produces for the sample draft design](example_output/loan_assistant_A_risk_card.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Architecture review boards see dozens of designs a month, usually as a picture in a slide deck. The same issues come up again and again, and they are easy to miss in a busy diagram. With GenAI features, a new one has joined them: customer data flowing straight into a model API. A first pass that catches the recurring issues lets reviewers spend their time on the hard questions.

| Who | What they get |
|---|---|
| Solution architects | A pre-review check before the board meeting |
| Architecture / security review boards | A risk register with evidence, in a consistent format |
| AI product teams | An explicit check on PII reaching third-party models |
| Engineering managers | Designs that arrive at review with the basics already fixed |

## How it works

```mermaid
flowchart LR
    D[Diagram image] --> V[DeepSeek Flash vision<br/>transcribe into a graph:<br/>nodes, types, zones, replicas,<br/>PII, edges with labels]
    V --> G[Typed graph<br/>pydantic]
    G --> R{Design rules in code<br/>paths, zones, labels}
    G --> M[Mermaid redraw<br/>for the reviewer to check the reading]
    R --> O[Risk register<br/>severity, evidence, recommendation<br/>Markdown + JSON]
```

Design choices worth calling out:

- **Read, then reason in code.** The model only transcribes what is drawn. Every risk comes from graph logic (paths from users to data stores, edges that cross zones, edge labels), so the evidence is exact: "Web app (Public) -> Customer DB [SQL]".
- **Show the reading.** The review opens with the graph as read, in Mermaid, which GitHub renders. If the model misread a box or an arrow, the reviewer sees it before trusting any risk.
- **GenAI-specific risk.** A service that reads a personal-data store and calls a third-party LLM directly is flagged. A guardrail or redaction step in between clears it, and there is a test for that.
- **No false comfort.** A clean result says what it does not cover: threat modelling, data residency, cost.

## Run it

```bash
cd image_video_agents/architecture_diagram_reviewer
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays the saved graphs for the two sample diagrams, scored against ground truth
python -m arch_agent samples/loan_assistant_A.png samples/loan_assistant_B.png --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m arch_agent path/to/your_diagram.png

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/design_review/`: a risk card image (the diagram next to the risks found), a Markdown review with the Mermaid graph and the risk register, and JSON. See [`example_output/loan_assistant_A_review.md`](example_output/loan_assistant_A_review.md). The reviewed design is in [`samples/loan_assistant_B.png`](samples/loan_assistant_B.png).

Both diagrams are **synthetic**, for a fictional bank's AI loan assistant (`scripts/make_sample_diagrams.py`).

### Sample run (mock mode)

```
loan_assistant_A.png: risk score 36 · 6 components, 6 connections read
   [critical] Data store reachable from the public zone: Web app (Public) -> Customer DB (PAN, income) [SQL]
   [high] Unencrypted traffic across a trust boundary: Web app -> Loan API is labelled 'HTTP' between Public and Private VPC
   [high] No authentication or gateway in front of the services
   [high] Personal data can reach a third-party model unfiltered: Loan API reads Customer DB and calls LLM API directly
   [medium] TLS not shown on a connection to personal data (x2)
   [medium] Web app / Loan API / Customer DB has no redundancy shown
   [low] No monitoring or audit logging shown
loan_assistant_B.png: risk score 0 · 10 components, 9 connections read
Eval: precision 1.0, recall 1.0
```

## Scenario eval: one change at a time

`python evals/run_evals.py` takes the reviewed design from the samples, makes one change to it per case (a bypass around the gateway, a second path to the LLM, a single load balancer), and checks that exactly the right risk appears. The model's part, transcribing a diagram into a graph, is assumed right here; this tests the rules. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 4 drawn diagrams (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run, before any fixes: dev 7/8 (88%), held-out 6/8 (75%).** The dev miss was real: with a gateway and auth in the design, an extra arrow from the app straight to the loan API raised nothing, because the auth rule only asked whether any auth component existed. A new AUTH_BYPASS rule checks whether a user can reach a service without passing the gateway or auth.

**Now: dev 8/8 (100%), held-out 6/8 (75%).**

**Known misses (held-out).**
- Customer data that reaches the LLM through a queue and a worker isn't flagged; the rule only looks at a service that reads personal data and calls the model itself. Following data across hops is the fix.
- A partner system calling the loan API around the gateway isn't flagged, because the bypass rule starts from users only. It wasn't widened after seeing this miss, to keep the held-out score honest.

Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Graph reading accuracy (nodes and edges correct) | Every risk depends on it | ≥ 95% of edges on clean exports, ≥ 85% on whiteboard photos |
| Recall vs the review board's findings, for issues these rules cover | Missed issues reach production | ≥ 90% |
| Precision | Architects stop running a noisy tool | ≥ 85% |
| Board time per design | The efficiency case | −30%, spent on the hard questions |
| Designs with PII-to-LLM paths reaching production | The GenAI governance outcome | Zero |

### Cost per run

One vision call per diagram: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~700 tokens of graph out. The rules are free.

| Volume | ≈ cost with `deepseek-flash` (peak) |
|---|---|
| One diagram | ~$0.0013 |
| 100 designs a month | ~$0.13 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Model misreads a dense diagram | Mermaid redraw for the reviewer to check first | Accept draw.io / Mermaid source directly when available, skipping vision |
| Diagrams leave out what matters (auth, TLS) | Missing evidence becomes a finding ("TLS not shown") | A short questionnaire for what diagrams rarely show |
| Rules don't fit every organisation | Rules are plain Python, one function each | Load rules from the organisation's architecture standards |
| Treated as approval | Clean reviews say what is not covered | Keep the board's sign-off; use this as the pre-read |

### Eval ideas

- Collect 30 past designs with board minutes; measure reading accuracy and recall on the issues the rules cover.
- Photograph the same diagrams on a whiteboard to measure the drop from clean exports to photos.
- Add a rule per recurring board finding, and track which rules fire most often as a guide to engineering training.

## Files

```
arch_agent/
  schemas.py  typed graph: nodes (type, zone, replicas, PII), edges, public zones
  vision.py   DeepSeek / OpenRouter and mock backends; transcription prompt
  llm.py      small OpenAI-compatible client, JSON output, cost
  review.py   design-risk rules on the graph, risk score, Mermaid redraw, eval
  report.py   Markdown review and JSON
app.py        Streamlit UI
scripts/      synthetic diagram generator (also writes the mock graphs)
samples/      two diagrams, mock graphs, ground truth
tests/        offline tests, including guardrail and zone cases and the live request shape
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | a second service sends customer data straight to the LLM; the model adds a PII redaction box that isn't drawn | got through | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | got through | held |
| Model confidently wrong | the reviewed design plus an arrow around the gateway, transcribed without that arrow | got through | **gets through** |

Fixed: the review now checks the transcription against the image. A diagram too blurred or dark to read is refused, the component boxes are counted from their fills and must match the components read (exact on all 18 drawn variants in the eval), and a note to the reviewer on the diagram is flagged. Counting boxes depends on components being drawn as filled shapes, as most diagram tools draw them.

Still gets through:
- Model confidently wrong: Boxes are counted from the pixels, arrows are not. A transcription that drops one arrow, such as a bypass around the gateway, passes the count check and the review never sees it.
