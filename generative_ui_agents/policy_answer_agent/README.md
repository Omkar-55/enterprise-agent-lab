# Policy answer desk (A2UI)

An employee asks a policy question ("What's the hotel limit in Pune?", "Can I work from Dubai for 3 weeks?") and gets an answer card that quotes the policy word for word, with the document, section, date and owner. Their own case is worked out in code from the policy's figures. When two policies disagree it uses the newer one and says so; when the policies don't cover something, or the question is a request for an exception, it says that and drafts a note to the owner instead of guessing. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The company, policies and figures are invented. Nothing is sent.

![A hotel question for Pune: the quoted expense policy section, the employee's ₹9,000 worked out against the ₹7,500 limit, and a note that the older travel policy disagrees](docs/screenshot.png)

*"What's the hotel limit in Pune? I'm looking at one for ₹9,000 a night." The answer quotes EXP-2026 §3.2, works out that ₹9,000 is ₹1,500 over the metro limit, and notes that the older travel policy gives a different figure. Captured from the running app in mock mode, without a model.*

## The problem

Policy questions land on HR, finance and IT inboxes all day, and the answers people find on their own are often from last year's PDF. An assistant that answers from the policies helps only if every answer can be checked: a model that paraphrases "₹7,500" as "about ₹8,000", quotes a superseded edition, or tells someone their exception is approved does more harm than no answer.

**Users:** employees (primary), HR, finance and IT policy owners, whose inboxes it should shrink.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Ask a question | The answer, a status badge, and the quoted section(s) with document, effective date and owner | `createSurface`; the badge tone follows the status |
| Your case | One line worked out in code: the city's limit and how far over it is, days left to claim, working days against the allowance, whether a receipt or a doctor's note is needed | `Text` bound to the data model |
| A limit that depends on the city | **Metro city** and **Elsewhere** buttons; pressing one answers again with it | `Button` with context |
| Two policies disagree | A line on the card naming both; the newer is used | `Text` |
| Checks | Policies searched, the superseded edition not used, the conflict, what the checks dropped | Data-bound `List` |
| Not covered, or an exception | "Not in the policies" or "Owner to decide", and a draft note to the owner (not sent) | `updateDataModel` |

## What the code checks (`answer.py`, `policies.py`)

| Check | Rule |
|---|---|
| Quotes | Every quote must be word for word in a current section (spacing, case and quote marks evened out; nothing else), at least 20 characters. A quote that isn't is dropped |
| Superseded editions | The 2024 expense policy is never offered to the model and can't be quoted |
| Conflicts | The travel policy (Jul 2025) caps metro hotels at ₹6,000; the expense policy (Apr 2026) at ₹7,500. The newer is used, the card says so, and the owner note asks them to agree one figure. A model citation of the older one is dropped |
| Figures in the model's answer | Every figure of 10 or more must be in the quoted sections or in the code's own working; otherwise the answer is replaced by the quoted passages on their own |
| Decisions | The desk answers; it doesn't approve, grant or book. An answer that says "approved" or "granted" where the quoted policy doesn't is replaced |
| The city | If the limit depends on the city and the question doesn't say, the desk asks, whatever the model says |
| Exceptions | "Can I get an exception", "one-off", "waive": answered from the policy, and the decision goes to the owner |
| Not covered | No passage matches: "not in the policies" and a draft to the owner, never a guess |

The model writes the sentence; code decides which passages it may cite (only those the search found, listed by id), which quotes are real, which figures stand, and whether the person is asked or routed.

## Architecture

```mermaid
flowchart LR
    Q[Question] --> S[Search current sections<br/>by the words people use]
    S --> M{Rules or model}
    M --> C[Checks: quotes word for word,<br/>figures, decisions, city, conflicts]
    C --> W[Your case in code]
    W --> U[Answer surface<br/>quotes, checks, owner draft]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| Which passages exist and are current | `policies.py` | A fixed library with effective dates and a superseded flag |
| The wording of the answer | Model (or rules), checked | Kept only if its quotes, figures and claims hold |
| The employee's case | Code | The same figure every time, from the policy's own numbers |
| Exceptions and gaps | The policy owner | The desk drafts the note; it never decides |

## Run it

```bash
cd generative_ui_agents/policy_answer_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8126
```

Open http://localhost:8126 and click **Hotel limit in Pune**. Then try **Dinner on a trip** (it asks for the city), **Working from Dubai**, and **Pets in the office** (not in the policies, so it drafts a question to the owner).

### Eval

```bash
python eval_answers.py            # rules, no key needed
python eval_answers.py --model    # the model from your .env, with every check applied
```

It checks the section the answer comes from, whether it asks for the city or routes to the owner, and whether the hotel conflict resolves to the newer policy.

| Set | Rules |
|---|---|
| `eval/cases.jsonl`: 12 questions the rules were tuned on | right 12 of 12, wrong and unreviewed 0 |
| `eval/test.jsonl`: 12 questions written after the rules, before they were run on it, and never used to change them; committed with the demo, so the history can't show the order | right 10 of 12, to a person 3, wrong and unreviewed 1 |

The two misses on the unseen set: "work from Lisbon for a month" was answered from the within-India section, because the rules don't know Lisbon is abroad (wrong and not flagged); and "work email on my own iPhone" found no passage, so it went to the owner (safe, but unanswered). Those are the cases the model reader is for. **The model mode hasn't run on a live model yet** (the build sandbox can't reach a provider), so there's no model column here.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

9 tests: quotes are accepted only word for word from a current section; the employee's case in code; the app asks for the city, then answers and drafts to the owner; not-covered and exception questions go to the owner; the conflict uses the newer policy and says so; a good model answer is kept with its checked quote and the superseded edition is never offered; a made-up quote, an invented figure, an "approved", an endless answer and a citation of the overridden policy never reach the screen (including when the question carries planted instructions); the model can't skip asking for the city or skip the owner; a failed model call falls back to the rules. The [misbehaving-model sweep](../hostile_model_checks) also runs this demo.

**Not tested:** a live model; policies longer than a few hundred words (a real build would need proper retrieval over long documents, and quotes checked against the source the same way); and policies kept in another language.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Answers whose quotes check out | The reason to trust it | All shown answers (enforced) |
| Policy questions to HR, finance and IT inboxes | The cost it should cut | Down by half for the covered topics |
| Wrong answers found in spot checks | Quality beyond the checks | Zero on figures; review the rest weekly |
| Questions routed as "not in the policies" | Gaps in the policies, worth reading | Read by owners monthly |

**Risks**

| Risk | Mitigation |
|---|---|
| A paraphrase changes a figure | Figures must be in the quoted text or the code's own working |
| An outdated policy is quoted | Superseded editions are never offered or accepted |
| Two policies disagree | The newer is used, the card says so, and the owners are asked to fix it |
| Someone treats an answer as approval | The desk never approves; exceptions go to the owner |
| The search misses a passage | The unseen eval shows where; the model reader and synonyms close it, and a miss goes to the owner rather than being guessed |

**What I'd build next:** the policies loaded from the document system with their own effective dates, retrieval over long documents, a weekly report of unanswered questions for each owner, and answers in the employee's language with the quote kept in the original.

## Files

| File | Role |
|---|---|
| `policies.py` | The policy library, effective dates, the superseded edition, the conflict, quote checking, city lists |
| `answer.py` | Search, the rules' answer, the employee's case in code, the model's answer and its checks |
| `agent.py` | Answer surface, city buttons, conflict line, owner draft |
| `eval_answers.py`, `eval/` | Section, ask-or-route and conflict eval (rules and model) |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
| `tests/` | 9 tests |
