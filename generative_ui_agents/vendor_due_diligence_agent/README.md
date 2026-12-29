# Vendor due diligence agent (A2UI, live updates)

Third-party due diligence on a new vendor, run as a long job whose screen fills in as evidence is found. Ten checks (registry, tax, ownership, sanctions, adverse media, finances, security, data protection, insurance, references) run three at a time, and each piece of evidence lands with its source. When screening finds a **possible sanctions match**, a card asks a person to decide while the other checks keep running; the recommendation waits for that decision. Documents the reviewer receives ("SOC 2 Type II report received", "the DPA was signed") resolve findings, even before the check that needs them has reported. Every streamed update is validated by Google's `a2ui-core`.

> Demo only. The companies, people, sources and findings are invented and canned so it runs offline. Nothing is sent to the vendor or to procurement.

![Kestrel Analytics mid-run: four checks complete, a possible sanctions match waiting for a person, evidence listed newest first](docs/screenshot.png)

*Kestrel Analytics mid-run. The possible match has stopped the recommendation, not the run. Captured from the running app in mock mode, without a model.*

![Start, a SOC 2 report recorded before its check reports, the match cleared with a note, the DPA recorded, then conditions and the summary](docs/demo.gif)

## The problem

Vendor onboarding waits on due diligence that takes days, and the person who has to sign off sees it only at the end, as a PDF. A name match on a screening list stops everything, even when one look at a date of birth would clear it. Documents the vendor sends arrive in someone's inbox and never reach the file. Risk teams want the evidence and its source, not a score.

**Users:** third-party risk and procurement teams, and the business owner waiting for the vendor.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Start | Header with the service and inherent risk tier, four KPI tiles, Pause and Resume, tabs for Evidence, Checks, Conditions, Documents and Summary | `createSurface`, with `stream: true` in the reply |
| Running | Each piece of evidence lands at the top of the Evidence tab with its source; check statuses, residual score and recommendation update in place | Server-sent events on `GET /api/stream`, one `updateDataModel` each |
| Possible match | A card for a person, inside the surface; the run carries on | `List` template; "Not the same person" needs a written note (`@checks`), "Confirm match" means reject |
| Document received | The finding is marked resolved with the reviewer's words; if the check hasn't reported yet, it's applied when it does | Message, read by rules or a model, checked in code |
| Done | Recommendation, conditions, and a summary drafted for procurement | Final streamed event, then `{"done": true}` |

## The rules (`checks.py`)

| Rule | Detail |
|---|---|
| Inherent tier | High if the vendor processes personal data or gets system access; else Medium above ₹25 lakh a year, otherwise Low |
| Severity | info 0, low 5, medium 15, high 30 points while open |
| No fix | A high finding with no condition that would fix it means Don't approve yet |
| Sanctions | A possible match blocks any recommendation until a person decides; a confirmed match means Reject, whatever else |
| High findings | On a high-risk vendor, two or more open high findings mean Don't approve yet |
| Conditions | Every open finding with a condition becomes one; with no conditions left, Approve |
| Documents | Recorded as the reviewer's word, not as a verified source; cover amounts and report types are checked in code (₹5 crore cyber cover, SOC 2 Type II not Type I) |

For Kestrel Analytics: a possible match on a director (cleared with a note in the GIF), no SOC 2 report, no signed data processing agreement, low cyber cover and a loss-making balance sheet. Clearing the match with the SOC 2 report already in moves it to Approve with conditions. For Northbay Metals, a parts supplier, the only condition is a pollution board clearance after a 2024 fine.

## Architecture

```mermaid
flowchart LR
    S[Run due diligence] --> T["/api/turn → createSurface, stream: true"]
    T --> E["GET /api/stream (SSE)"]
    E -->|each piece of evidence| A[checks.py: status, score, recommendation] --> V[a2ui-core validates] --> U[updateDataModel → screen]
    E -->|possible match| F[Card for a person] -->|clear with a note / confirm| A
    D[Document in words] --> R{Rules or model} --> K[Kind named in the message,<br/>amounts checked in code] --> A
```

It uses the shared kit's optional server-sent event stream, the same one the [bank reconciliation](../bank_reconciliation_agent) uses. That demo pauses for a person to change the rules; this one keeps running and hands a person one decision inside the live screen.

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What each source found | The source (canned here) | Shown with its name on every piece of evidence |
| Score and recommendation | `checks.py` | The same answer every run, with the reason under the tiles |
| Whether a name match is the same person | A person | It's a judgment, and the note goes on the record |
| What a document is | Model (or rules), checked | It must be named in the message; amounts and report types are checked in code |
| Whether to onboard | Procurement and the business owner | The summary is a draft for them |

## Run it

```bash
cd generative_ui_agents/vendor_due_diligence_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8122
```

Open http://localhost:8122 and click **Kestrel Analytics (data vendor)**. While it runs, click **SOC 2 report received**. When the match card appears, write why it isn't the same person and press **Not the same person**. Click **DPA signed**, then look at **Conditions** and **Summary**. Try **Confirm match** on a second run to see Reject, and **Northbay Metals** for a lower-risk vendor.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

6 tests: evidence order three checks at a time, the risk rules (waiting, reject, don't approve yet, conditions), the document reader (Type I refused, cover below the standard refused), a model unable to name a document the message doesn't, the Kestrel flow over HTTP (a document before its check, pause and resume mid-stream, the match card, a note too short, clearing, documents, the summary), and a confirmed match, Northbay, and stale screens.

**Not tested:** this hasn't run against a live model, and the sources are canned. A real build would call a company registry, the tax portal, a screening service, a news search and the vendor's security questionnaire, each with its own rate limits and failures; the stream would also need to reconnect after a dropped connection.

## Eval

```bash
python eval_assessment.py            # rules, no key needed
python eval_assessment.py --model    # the model reader for documents, from your .env (the recommendation is always code)
```

Two parts: the recommendation from a set of findings (tiers, open and resolved findings, possible matches cleared or confirmed, runs still going), and which finding, if any, a document the reviewer mentions should resolve. The mistake that matters is a green light that shouldn't be: a wrong "Approve", or a finding marked resolved when the document isn't really in hand. Those count as **wrong and unreviewed**; anything else keeps a person in the loop.

| Set | Right | To a person | Wrong and unreviewed |
|---|---|---|---|
| First held-out set (13 cases, run once on Dec 29) | 10 | 5 | 2 |
| Practice, after the fixes (41 cases, including the first held-out set) | 41 | 22 | 0 |
| Fresh held-out set (14 cases, written after the fixes but committed with them, so the history can't show the order; run once) | 13 | 5 | 1 |

The first held-out set found two misreads: "the DPA **will be** signed next week" was taken as signed, and "SOC2 type 1" (with a digit) as a full report. The fix: a document that isn't in hand yet (a promise, a plan, a draft, "awaiting", "not received", "hasn't") never resolves a finding, and the agent says it will resolve it once the document arrives; "Type 1", "Type I" and "type one" are all refused; "ISO/IEC 27001" is recognised. Twelve new practice cases cover those wordings and the opposite cases that must still pass. The fresh held-out set found one more: "**They'll** send the signed DPA tomorrow" was taken as signed, because the contraction wasn't on the list. It's left unfixed so the number stays honest, and it's the case for a model with these checks around it.

### The shared check for words that flip the meaning

Every unreviewed miss above had the same shape: the reader found the right nouns and a verb, and missed a word that changed what was meant ("except", "what if", "don't", "will", a filter it doesn't know). [`a2ui_kit/guard.py`](../a2ui_kit/guard.py) now looks for those words before a reading is acted on, in front of both the rules and the model reader; when it finds one, nothing changes and the person is asked to say it as one plain instruction. The aim is fewer wrong changes with nobody asked, at the cost of a few more questions.

| Set | Without the check | With the check |
|---|---|---|
| Fresh round 1 (10 cases, written and pushed before the check existed) | 7 right, 3 wrong and unreviewed | 10 right, 0 |
| Fresh round 2 (8 cases, written after the check was written; pushed before the check was pushed or run; run once) | 6 right, 2 | 6 right, 2 |

Round 1 was written by the same author before the check, so it isn't blind: the check's words were chosen knowing the kinds of miss it holds. Round 2 is the honest number. On the frozen held-out set above, with the check: 14 of 14, 0 wrong and unreviewed ("They'll send the signed DPA tomorrow" is now held). What it costs and what it misses: "clearance received, though it names their old address" and "DPA signed by the vendor only" still resolve their findings: "though" and "only" aren't cues here. Those are left as they are.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Days from vendor request to decision | The business waits on this | Down by half |
| Share of name matches cleared within a day | The usual bottleneck | Most |
| Findings with a source attached | Audit asks for it | All |
| Documents received but not on file | The inbox gap | Zero |

**Risks**

| Risk | Mitigation |
|---|---|
| A match cleared too quickly | A written reason is required and shown in the summary; confirm is one press and means reject |
| A reviewer says a document arrived when it didn't | Recorded as their word with "file the document"; a real build would ask for the file |
| A source is down and a check never finishes | Not handled here; a real build would time out the check and say so on screen |
| A model misreads a document | The kind must be named in the message, and amounts and report types are checked in code |

**Eval ideas**

- A year of past vendor files: does the recommendation match what risk decided, and where not, why?
- Seeded name matches (true and false) to measure how often people clear correctly with the evidence shown.
- Time to decision with the live screen against the end-of-run PDF.

**What I'd build next:** real sources behind each check, a request to the vendor for missing documents (drafted for a person to send), re-screening on a schedule after onboarding, and the file pushed to the procurement system on approval.

## Files

| File | Role |
|---|---|
| `checks.py` | Vendors, evidence per check, the order it arrives in, the risk rules |
| `intake.py` | Rule and model readers for documents the reviewer receives |
| `eval_assessment.py`, `eval/` | Recommendation and document eval: development and frozen held-out sets |
| `agent.py` | The surface, the evidence stream, the match card, documents, pause and resume |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
