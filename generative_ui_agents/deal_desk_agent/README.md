# Deal desk agent (A2UI)

A pricing assistant for B2B sales reps. The rep describes what the customer wants in a sentence; the agent builds a quote from the price book, applies the automatic discounts, shows annual and total contract value, gross margin and who has to approve it, and offers other deal structures that give the customer the same price for less approval. Every screen is an [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) surface validated by Google's `a2ui-core`.

> Demo only. The product, price book, policy and customers are invented. No quote is sent and nobody is asked to approve anything.

![Northwind quote with three structures that reach 25% off with less approval](docs/screenshot.png)

*Northwind quote with three structures that reach 25% off with less approval. Captured from the running app in mock mode, without a model.*

## The problem

Discount requests are where B2B margin leaks. Reps negotiate in email, guess at what their manager will accept, and send the deal desk a spreadsheet. The deal desk then spends days on back-and-forth that could have been avoided if the rep had known that a 3-year term gets the customer the same price with half the approval. Meanwhile the margin floor and the services discount cap are enforced by memory.

**Users:** account executives (primary), sales managers and the deal desk who approve discounts, and finance watching margin.

## What it does

| Step | What you see | Protocol detail |
|---|---|---|
| Describe the ask | "Northwind Foods wants 6 sites, 180 users, analytics and premium support, 1 year, and 25% off" | Rules or the model read it; model numbers must appear in the message |
| Quote | Annual value, total value, discount off list, gross margin, the approver it needs | `KpiTile` and a `StatusBadge` bound to the data model |
| Configure | Sites, users, add-ons, term, payment, extra discount and services discount; Recalculate | `TextField` numbers, `ChoicePicker` chips, two `Slider`s, `@checks` |
| Line items | List and net price per line, with the automatic discounts named | `DataTable` |
| Options | Up to three structures that reach the customer's ask, cheapest approval first; **Use this** applies one | `List` **template**; `updateDataModel` |
| Submit | Needs a reason above the rep's 10%; builds the approval chain | New surface with the summary and the chain |

## The policy (`pricing.py`)

| Rule | Detail |
|---|---|
| Volume discount (automatic) | 5% on seats from 100 users, 10% from 200, 15% from 500 |
| Multi-year discount (automatic) | 4% for 2 years, 8% for 3 years |
| Quarterly payment | Adds 3% |
| Extra discount authority | Rep up to 10%, sales manager to 20%, VP sales to 30%, CFO above |
| Margin floor | Gross margin over the term below 60% always needs the CFO |
| Services | Implementation can't be discounted more than 10% |
| Approval chain | Every level from the sales manager up to the one the deal needs |

The customer asks for a price off list, so the agent starts from the smallest extra discount that gets there once volume and term discounts are counted, not from the number they said. **Options** searches term (1 to 3 years), payment and extra discount in 1% steps and keeps the cheapest-to-approve way to reach the ask. For Northwind, 25% off on a 1-year deal needs the VP; a 3-year annual deal gives the same 25% and only needs the sales manager, with a better margin.

## Architecture

```mermaid
flowchart LR
    M[Rep's message] --> I{Read the ask}
    I -->|mock| R[Rules]
    I -->|LLM| L[OpenRouter / DeepSeek / others] --> G[Grounding: numbers must<br/>be in the message]
    R & G --> P[pricing.py<br/>price book, automatic discounts,<br/>margin, approver]
    P --> Q[Quote surface<br/>KPIs, configure, lines]
    P --> O[Option search<br/>term × payment × discount]
    O --> Q
    Q -->|Recalculate / Use this| P
    Q -->|Submit + reason| A[Approval request surface<br/>chain by policy]
```

**Who decides what**

| Decision | Owner | Why |
|---|---|---|
| What the customer asked for | Model (or rules), grounded | Reps write the way they talk; a seat count nobody said can't sneak in |
| Prices, discounts, margin, approver | `pricing.py` | Policy has to be exact, and finance needs to audit it |
| Which structure to offer | The rep, from the options | It's a negotiation call |
| Approving the discount | The chain of people | Margin is a business decision |

## Run it

```bash
cd generative_ui_agents/deal_desk_agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add OPENROUTER_API_KEY or DEEPSEEK_API_KEY
uvicorn app:app --port 8111
```

Open http://localhost:8111 and click **Northwind, 25% off**. Open **Options** and press **Use this** on the first one to see the approver drop to the sales manager. On **Configure**, push the extra discount to 45% and Recalculate to see the margin floor send it to the CFO, or set the implementation discount to 15% to see the cap. On **Submit**, try without a reason first.

Without a key, messages are read with rules. With a key, the model reads them, and any number the message doesn't contain is dropped.

### Scenario eval

```bash
python eval_intake.py              # rules, no key needed
python eval_intake.py --compare    # rules and your model side by side (key in .env)
```

Three sets: `eval/cases.jsonl` is the development set the rules are improved against; `eval/test.jsonl` is the frozen test set (the held-out set from the first round), never used to change the rules; `eval/unseen.jsonl` was written after the last rule change and run once; it was committed together with that change, so the history can't show the order. The test set was seen once before this round's changes, and the new development cases cover the same kinds of wording, so treat the test number as optimistic and the unseen number as the honest one.

Two numbers matter: how often the reader is **right**, and how often it is **wrong without anyone being asked** (the errors that would go through). When the reader isn't sure, it sends the case to a person instead of deciding.

**Fail-safe.** When the rep plainly mentions a discount, term, sites, users, a competitor or the customer but the reader can't pick it up, the reply opens with **✋ I couldn't read ...** and asks the rep to check those on the Configure tab before submitting. With a model, any value dropped for not being in the message does the same.

| Set | Right | Wrong and unreviewed |
|---|---|---|
| Development (8) | 8 of 8 | 0 |
| Test, frozen (6) | 6 of 6 | 0 |
| Unseen (6) | 4 of 6 | 1 ("9 hubs" and "Freightly is cheaper") |
| Model + checks | Not run yet | Not run yet |

The unreviewed miss shows the limit of trigger words: *hubs* isn't a word for sites the rules know, and "Freightly is cheaper" has no competitor cue, so nothing told the rep to check.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

13 tests (11 for the A2UI demo, 2 for the MCP server): the scenario eval (development set must pass, no unreviewed errors on the frozen test set), the fail-safe, the rule reader, pricing policy (authority tiers, margin floor, services cap, payment and term effects), option search reaching the ask with less approval, the quote surface and the Use this button, Recalculate with the services cap, the CFO case and bad input, Submit needing a reason and building the chain, the grounding check on model output, and fallback when the model fails.

**Not tested:** this hasn't run against a live model yet, so reading real rep messages (ranges like "150 to 200 users", "same as last year") is unmeasured. Price book and policy are made up and much simpler than a real CPQ.

## Use it from an MCP client

The pricing also runs as an MCP server, `deal-desk`, so you can use it from an MCP client on your own laptop. Its tools are `price_deal` (the priced quote, shown in the view), `structure_options` (other terms and payment schedules that reach the customer's ask with less approval) and `submit_for_approval` (drafts the approval request; nothing is sent). The main tool declares an [MCP Apps](https://github.com/modelcontextprotocol/ext-apps) `ui://` resource, so a client that supports MCP Apps shows an interactive view inside the chat that **changes as the rep acts**: move the discount slider or change the term and the view re-prices through `tools/call`, and the annual value, margin, approver and approval chain update in front of them; a margin under the floor turns its tile amber. "Find structures that need less approval" lists options with a **Use** button that re-prices with that structure. A client without MCP Apps still gets the structured result and can call the same tools.

```bash
cd generative_ui_agents/deal_desk_agent
pip install -r requirements.txt          # includes the MCP Python SDK
python mcp_server.py                      # stdio server; your client starts this itself
```

To add it to a client that reads a JSON config (for example Claude Desktop's `claude_desktop_config.json`), use absolute paths:

```json
{
  "mcpServers": {
    "deal-desk": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/enterprise-agent-lab/generative_ui_agents/deal_desk_agent/mcp_server.py"]
    }
  }
}
```

With Claude Code: `claude mcp add deal-desk -- /absolute/path/to/.venv/bin/python /absolute/path/to/.../deal_desk_agent/mcp_server.py`. To poke at the raw protocol without a chat client, the MCP Inspector works too: `npx @modelcontextprotocol/inspector python mcp_server.py`.

Then ask something like "Price 6 sites and 180 users with analytics and premium support, the customer wants 25% off". The server calls no model and sends nothing.

**Tested:** 2 protocol tests (`tests/test_mcp_server.py`) run the same session in process and over stdio, the way a desktop client starts the server: list the tools, check that `price_deal` points at the `ui://` resource and has an output schema, read the resource (MCP App MIME type, no external scripts or fetches), and call every tool, covering each approval tier, the margin floor, the services cap, bad input, structure options sorted by approver, and a draft refused without a reason. A jsdom test (`tests/mcp_app_view.test.mjs`) runs the view with a fake host: the handshake, a slider move that re-prices and changes the approver from Account executive to VP sales, options with Use, the draft, and a tool error shown to the rep. **Not tested:** it hasn't been added to a real desktop client yet, so how each client draws the view is unconfirmed.

## PM notes

**Success metrics**

| Metric | Why | Target to test |
|---|---|---|
| Average discount off list | Margin | Down 2–4 points |
| Deals that reach the deal desk | Desk workload | −30%, because reps find in-authority structures |
| Time from ask to approved quote | Sales speed | Days to hours |
| Share of deals using a suggested structure | Usefulness of options | Track; aim for 30%+ |
| Margin-floor exceptions | Finance risk | Down, and every one has a reason |

**Risks**

| Risk | Mitigation |
|---|---|
| A misread seat count or discount in the quote | Grounding check; the rep sees and edits every number |
| Reps game the options to always max out | Options only reach the customer's stated ask, never beyond |
| Policy drifts from what finance believes | Policy lives in one file with tests; changes go through review |
| Quote sent before approval | Submit builds an approval request; sending to the customer is a separate step |
| Customer data in prompts | Only the rep's sentence goes to the model |

**Eval ideas**

- 200 real deal requests from CRM notes, labelled with the configuration; field accuracy for rules vs model.
- Replay last year's approved deals: how many could have been approved one level lower with a suggested structure, and at what margin difference.
- A/B with reps: time to a submitted quote and the discount they end up at.

**What I'd build next:** CRM opportunity sync, ramped pricing (year 1 lower), a renewal view that compares with the current contract, and approvals in the same inbox pattern as the service request demo.

## Files

| File | Role |
|---|---|
| `pricing.py` | Price book, automatic discounts, deal maths, approval tiers, option search, Indian number format |
| `intake.py` | Rule and model readers for the rep's message, with the grounding check |
| `agent.py` | Quote surface (configure, lines, options, submit), recalculation, approval request |
| `app.py`, `static/index.html` | FastAPI app and chat page with protocol inspector |
| `mcp_server.py`, `mcp_app.html` | The same pricing as an MCP server with an MCP Apps view |
