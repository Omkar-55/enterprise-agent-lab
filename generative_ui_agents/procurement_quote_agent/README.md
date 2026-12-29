# Procurement quote agent (A2UI)

A buyer's assistant for comparing vendor quotes. Five vendors answer the same request for quotation in five different shapes: per unit or total, with or without GST, in rupees or dollars, with different warranties and payment terms. The agent reads each quote, prices it like for like, checks it against the RFQ and the vendor master, scores it with weights the buyer can change, and prepares an award draft that follows purchasing policy. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The RFQ, vendors and quotes are invented. No purchase order is raised and no message goes to any vendor.

![Five vendor quotes ranked on landed cost, with the two that miss the RFQ](docs/screenshot.png)

*Five vendor quotes ranked on landed cost, with the two that miss the RFQ. Captured from the running app in mock mode, without a model.*

**See it in use:** Compare five quotes, open each vendor's checks, change a weight and re-score, then write the justification and prepare the award.

![Compare five quotes, open each vendor's checks, change a weight and re-score, then write the justification and prepare the award](docs/demo.gif)

## The problem

Comparing quotes is mostly spreadsheet work: copy numbers out of emails and PDFs, convert currencies, add GST where it's missing, notice that one vendor quoted a 1-year warranty, and work out what "50% advance" really costs. It's slow and error-prone, and the policy checks (approved vendor, current documents, three valid quotes, who signs) get done from memory. Auditors then ask why the cheapest quote wasn't chosen.

**Users:** buyers and procurement analysts (primary), budget owners who approve awards, and finance or audit reviewing the decision trail.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Compare | KPIs (quotes, how many meet the RFQ, best landed cost, budget) and a recommendation | `KpiTile` bound to the data model |
| Ranking | Every quote on one landed cost, with delivery, warranty, payment terms, score and status | `DataTable` |
| Checks per vendor | Each vendor's checks, how its landed cost was built, how it was read, and the quote text itself | `List` **template** with a `DataTable` in each card |
| Weights | Four sliders (cost, delivery, warranty, rating) and Re-score | `Slider` components; re-scoring sends `updateDataModel` and keeps what you already typed in the award tab |
| Award | Pick a vendor, add a justification if policy needs one, prepare the award | `@checks` in the browser; the server applies the full policy |
| Award draft | Summary, justification, approval chain by amount, and draft messages to the other vendors | New surface; Submit marks the first approval as waiting (demo) |

**The quotes** (in `procurement.py`):

| Vendor | What makes it tricky | Result with default weights |
|---|---|---|
| Nimbus Systems | Per-unit price plus GST, 30 days credit | Top score, ₹45.9 lakh landed |
| Orbit IT Solutions | Total price **including** GST, 1-year warranty, 50% advance | Meets the RFQ once a warranty extension is priced in; fastest |
| Keystone Computers | Cheapest real quote | Out: its documents on file expired on 15 Dec |
| Vertex Global Trading | Dollars, 8 GB RAM, 100% advance, no validity date | Out on five checks, including not being an approved vendor |
| Lumen Devices | Best specs and terms | Meets the RFQ but is over budget |

## How the numbers work

| Rule | Detail |
|---|---|
| Landed cost | Quoted price → rupees (fixed demo rate) → plus 18% GST if not included → plus the cost of extending a short warranty to 3 years → adjusted for payment terms at 12% a year (advance costs money, credit saves it) |
| RFQ checks | Approved vendor, vendor documents current, 16 GB RAM, warranty stated, delivery by the need date, quote still valid |
| Score | Out of 100 for quotes that pass every check: cost, delivery and warranty relative to the best compliant quote, and vendor rating, weighted by the sliders. Failing quotes score 0 |
| Award policy | Vendor must pass every check; landed cost within budget; a 30+ character justification if fewer than three quotes pass or if it isn't the top score; department head signs, and the CFO too above ₹40 lakh |
| Messages to other vendors | Drafted with the award, sent only after approval. A vendor that failed only on expired documents is asked to renew them |

**Grounding check for the model.** With a key, a model reads each quote into a schema. Every number it returns must appear in the quote's own text, the validity date's day and year must appear, and GST or currency claims need the words in the text. Anything else is dropped and shown as "dropped as ungrounded", so the comparison never rests on a number no vendor wrote.

## Architecture

```mermaid
flowchart LR
    Q[Five quotes<br/>free text] --> X{Read}
    X -->|mock| R[Regex reader]
    X -->|LLM| L[OpenRouter / DeepSeek / others<br/>JSON schema] --> G[Grounding check:<br/>numbers must be in the text]
    R & G --> N[Landed cost<br/>GST, FX, warranty, terms]
    VM[(Vendor master)] --> C[RFQ + policy checks]
    N --> C --> S[Weighted score]
    S --> U[Comparison surface<br/>tabs, sliders]
    U -->|Re-score| S
    U -->|Prepare award| P[Award policy<br/>budget, 3 quotes, justification, approvers]
    P --> A[Award draft surface<br/>+ draft vendor messages]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What each quote says | Model (or rules), grounded in the text | Reading messy text is the model's job; inventing numbers isn't |
| Landed cost, checks, score | Code | Has to be the same every time and explainable to audit |
| How much each factor matters | The buyer, with sliders | It's a business judgement, and it's visible |
| Who gets the order | The buyer, then the approvers | Spending money is a person's decision |

## Run it

```bash
cd generative_ui_agents/procurement_quote_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8109
```

Open http://localhost:8109 and click **Compare the quotes**. Open **Checks per vendor** to see why Keystone and Vertex are out and how each landed cost was built. On **Weights**, push delivery up and press Re-score to see Orbit take the top spot. On **Award**, try Orbit without a justification, then Lumen, then Nimbus.

Without a key, quotes are read with regular expressions. With a key, the model reads them and the grounding check runs; any quote the model fails on is read with the rules instead.

### Extraction eval

```bash
python eval_extraction.py            # regex reader, no key needed
python eval_extraction.py --model    # model reader with the grounding check, uses your .env
```

`eval/quotes.jsonl` holds 12 labelled quotes in different shapes: per unit or total, lakh and "k" amounts, GST included, extra or not stated, warranty in words, delivery in weeks, advance plus credit, a regret letter with no price. The rules were written against these. `eval/heldout.jsonl` holds 6 more, written afterwards and never used to change the rules.

| Reader | Development set (12) | Held-out set (6) |
|---|---|---|
| Rules | 12 of 12 quotes fully correct | 1 of 6 quotes fully correct, 87% of fields |
| Model + grounding | Not run yet | Not run yet |

The held-out number is the honest one: regular expressions only know the phrasings they were written for ("₹79,999/- per piece", "credit period 30 days" and "full payment in advance" all slip through). That's the case for the model reader, and the eval is how to prove it before trusting it. Run it with your key and put the numbers in this table.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

12 tests (10 here plus 2 protocol tests for the MCP server): the rule reader on all five formats, like-for-like landed cost (GST, warranty top-up, payment terms, Indian number format), checks for expired documents and unapproved vendors, the award policy, re-scoring that moves the pick and keeps typed award details, the award draft and submit, the grounding check with a scripted model, per-quote fallback when the model fails, the extraction eval (development set must stay at 100%, held-out fields at 80% or more), and lakh, "k" and word amounts.

**Not tested:** this hasn't run against a live model yet, so extraction accuracy on real quotes, and how often the grounding check drops a field, are unmeasured. The quotes are short invented texts, not real PDFs.

## Use it from an MCP client

The same logic also runs as an MCP server, `quote-desk`, so you can use it from an MCP client on your own laptop. Its tools are `compare_quotes` (the ranking, shown in the view), `read_quote` (one vendor's text and what was read from it) and `prepare_award` (checks the award against policy and drafts it; nothing is sent). The main tool declares an [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) `ui://` resource, so a client that supports MCP Apps shows an interactive view inside the chat: the ranking with each failed check, weight sliders with Re-score, and a vendor picker with a justification box and Prepare award. Every button is a `tools/call` back to the server. A client without MCP Apps still gets the structured result and can call the same tools.

```bash
cd generative_ui_agents/procurement_quote_agent
pip install -r requirements.txt          # includes the MCP Python SDK
python mcp_server.py                      # stdio server; your client starts this itself
```

To add it to a client that reads a JSON config (for example Claude Desktop's `claude_desktop_config.json`), use absolute paths:

```json
{
  "mcpServers": {
    "quote-desk": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/enterprise-agent-lab/generative_ui_agents/procurement_quote_agent/mcp_server.py"]
    }
  }
}
```

With Claude Code: `claude mcp add quote-desk -- /absolute/path/to/.venv/bin/python /absolute/path/to/.../procurement_quote_agent/mcp_server.py`. To poke at the raw protocol without a chat client, the MCP Inspector works too: `npx @modelcontextprotocol/inspector python mcp_server.py`.

Then ask something like "Compare the laptop quotes" or "Who should get RFQ-2026-118, and why?". The server keeps its state in memory for as long as the client keeps it running, calls no model itself, and sends nothing.

**Tested:** 2 protocol tests (`tests/test_mcp_server.py`) run the same session in process and over stdio, the way a desktop client starts the server: list the tools, check that `compare_quotes` points at the `ui://` resource and has an output schema, read the resource (MCP App MIME type, no external scripts or fetches), and call every tool, including bad weights, a non-compliant vendor and an award that needs a justification. A jsdom test (`tests/mcp_app_view.test.mjs`) runs the view with a fake host: the handshake, the table, Re-score and Prepare award going out as `tools/call`. **Not tested:** it hasn't been added to a real desktop client yet, so how each client draws the view is unconfirmed.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Time from last quote received to award draft | Buyer productivity | Hours to minutes |
| Fields corrected by buyers after extraction | Extraction quality | Under 2% of fields |
| Awards that fail audit or need rework | Policy compliance | Near zero |
| Savings vs the first-received or incumbent quote | Value | Track per category |
| Share of awards with a written justification, and its quality | Decision trail | 100% where policy needs one |

**Risks**

| Risk | Mitigation |
|---|---|
| Model misreads a price or invents one | Grounding check drops numbers not in the text; the quote text is shown next to the result |
| GST or currency silently mismatched | Landed-cost steps are shown per vendor; GST assumed excluded when a quote doesn't say, and that's stated |
| Weights tuned to justify a favourite | Weights are visible on the award; picking anyone but the top score needs a written reason |
| Awarding to a vendor with lapsed documents | Vendor master check blocks it |
| Vendors told before approval | Messages are drafts until approval |
| Over-trusting a fixed FX rate | Demo rate is labelled; a real system reads the treasury rate for the quote date |

**Eval ideas**

- 200 past quotes (emails and PDFs) labelled with the commercial fields; field-level accuracy for rules vs model vs model plus grounding.
- Count how often grounding drops a correct value (for example "₹46.6 lakh" written in words) and add normalisers for those cases.
- Replay past awards through the policy and see which would have been blocked, and why.
- Buyer study: same RFQ with and without the tool; time taken and errors found.

**What I'd build next:** PDF and spreadsheet quote ingestion, line-item quotes with partial awards, clarification requests drafted for missing fields, and the award approval in the same inbox pattern as the service request demo.

## Files

| File | Role |
|---|---|
| `procurement.py` | RFQ, vendor master, quotes, landed cost, RFQ checks, scoring, award policy, Indian number format |
| `extract.py` | Regex reader, model reader with JSON schema, grounding check |
| `agent.py` | Comparison surface with tabs and sliders, re-score, award draft, submit |
| `mcp_server.py`, `mcp_app.html` | The same logic as an MCP server with an MCP Apps view |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
