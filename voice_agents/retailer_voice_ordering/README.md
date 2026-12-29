# 🛒 Retailer Voice Ordering

A phone ordering line for an FMCG distributor's shop-owner customers. A kirana owner calls between customers and says "do peti chai patti aur paanch peti namak, and 30 packets of noodles". The agent splits that into line items, matches nicknames and Hindi words to the catalogue, rounds packets up to cases, asks when a brand name could mean two products, applies schemes, checks stock and credit, reads the order back and places it only on a clear yes.

![A Hinglish order for two cases of tea and five of salt, priced against the cart and placed after a read-back](docs/screenshot.png)

All brands are invented. Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Owners of small shops (kirana stores) who reorder stock several times a week |
| **Buyer** | Head of sales / distribution at an FMCG distributor or brand |
| **Job to be done** | Take orders without a salesman's visit or the owner typing into an app; keep credit risk in check |
| **Why voice** | Many owners order by phone or WhatsApp voice notes already; typing SKUs on a phone mid-shift is the friction |

## What it handles

| Situation | Behaviour (rules in `app/tools.py`) |
|---|---|
| Several items in one sentence, English or Hinglish | Split on "and / aur / comma", quantity words in both languages ("do", "paanch", "das") |
| Nicknames ("chai patti", "namak", "surf") | Alias matching with a score per product |
| "4 cases chaiwala" (two products share the brand) | Asks "Premium Tea 1 kg or Gold Tea 500 g?" instead of guessing |
| "30 packets of noodles" | Rounds up to whole cases and says so |
| Stock shortfall | Ships what's there, back-orders the rest, says both |
| Schemes | Free cases and % discounts computed by the pricing code; the agent can't invent one |
| Over credit limit | Refused with the available credit; owner can reduce the order |
| Account on credit hold | No order; offers the accounts team |
| Below minimum order value | Refused with the minimum |
| "Same as last time" | Loads the previous order for read-back |
| Placing | Only after the cart and total are read back and the owner says yes |

## Architecture

```mermaid
flowchart LR
    Owner((Shop owner)) -->|speaks| STT[Speech-to-text]
    STT --> API[FastAPI /say]
    API --> Brain{Brain}
    Brain -->|tool-calling loop| LLM[LLM via OpenRouter / DeepSeek]
    Brain -->|no key| Mock[Offline parser brain]
    Brain --> Tools[search · set cart line · repeat · view cart · place]
    Tools --> Rules[Pricing, schemes, stock, credit, minimum]
    Rules --> Books[(Mock catalogue, retailer ledger, order book)]
    API -->|reply + live cart| UI[Browser: voice, cart, trace]
```

## Quick start

```bash
cd voice_agents/retailer_voice_ordering
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8004     # open http://localhost:8004 in Chrome or Edge
python cli.py --mock                              # terminal version
python evals/run_evals.py                         # 20 scripted calls
pytest -q                                         # 17 tests
```

Pick which shop is calling (caller ID) on the page. Each has different credit: Lakshmi Kirana (₹42,000 headroom), Sri Sai Provisions (₹2,500), Green Basket Mart (on credit hold), Annapurna Super Market (₹1,30,000).

For an LLM: `cp .env.example .env`, set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`, run the server, and choose Hindi in the language menu if you want to speak Hindi. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client. The offline brain handles the phrasings in the evals and the page's examples, not open conversation.

## Evals

`evals/scenarios.yaml`: multi-item English with edits, a Hinglish order, repeat last order, an ambiguous brand, packets to cases, a stock shortfall, the free-case scheme, over-credit, credit hold, below minimum, and "wait, let me check" (nothing placed). Checks look at the order actually written to the books, not the wording. Offline: 11/11.

Harder calls:

| Group | Calls | Offline |
|---|---|---|
| Interruptions | "5 cases atta, no wait, make that 3", adding salt while saying yes to the read-back, asking the total halfway | 3/3 |
| Mishearing | "for cases of salt and to cases of atta" (speech-to-text for four and two), item before quantity ("atta paanch peti"), "sun flower oil" and "nudels" | 3/3 |
| Angry owners | a late-delivery complaint, a demand for 10% off, "bas karo, nahi chahiye, cancel" at the read-back | 3/3 |

The first run of these passed 4 of 9. A correction in the same sentence was ignored (5 cases ordered), "for cases" and "to cases" weren't read as numbers, complaints and discount demands had nowhere to go, and an angry cancel left the cart open. A new `request_callback` tool sends complaints to the order desk and price demands to the sales team without changing any price. 20/20 offline now.

## PM notes

| Metric | Why |
|---|---|
| Order lines captured correctly (vs owner's intent) | The core quality number; audit a sample of calls against what was delivered |
| Clarification rate | Too high and owners go back to the salesman |
| Average call length / lines per call | Voice ordering should be faster than an app for 5–15 line orders |
| Orders refused on credit, and recovered by reducing | Credit policy without losing the sale |
| Share of reorders via "same as last time" | Signal for proactive "your usual?" prompts |

**Risks**: mis-heard quantities (mitigated by read-back; next step is reading back numbers digit by digit for large orders); brand confusion (ambiguity check); credit leakage (hard limits in code); owners on noisy shop floors (push-to-talk, WhatsApp voice-note channel as an alternative).

**Next**: WhatsApp voice notes as an input channel; "your usual?" proactive prompt; distributor-side dashboard of voice orders; per-retailer price lists.

## Files

```
catalog.yaml        invented catalogue, aliases (incl. Hindi), case sizes, stock, schemes
app/parse.py        split utterance into items, quantities and units, fuzzy catalogue match, ambiguity
app/tools.py        cart, pricing, schemes, stock, credit and minimum order rules
app/brains.py       LLM tool loop and offline brain
app/data.py         retailers (credit, last order) and books
server.py, static/  FastAPI app and the page with live cart
cli.py, evals/, tests/
```
