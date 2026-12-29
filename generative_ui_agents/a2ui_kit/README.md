# a2ui_kit

Shared pieces for the generative UI demos. Each demo imports this folder, so run demos from their own folder as their READMEs say.

| File | What it does |
|---|---|
| `builder.py` | Helpers that build A2UI v1.0 messages and components as plain dicts |
| `validator.py` | Wraps Google's `a2ui-core` (STRICT mode) with three catalogs: basic, official VegaChart, and our insights catalog |
| `llm.py` | One `complete_json(system, user, schema)` call for OpenRouter, DeepSeek, Anthropic, Gemini, OpenAI or mock |
| `server.py` | FastAPI wiring: `/api/turn` takes a message, an A2UI `action` or a `callAgentFunction`, and returns validated A2UI messages |
| `catalogs/` | `vegachart_v1.catalog.json` (copied from the A2UI project, Apache-2.0), `insights_v1.catalog.json` (KpiTile, DataTable, StatusBadge) and `lending_v1.catalog.json` (agent-side functions for the loan demo) |
| `web/renderer.js` | A small vanilla-JS A2UI renderer covering the components these demos use, plus A2UI 1.0 agent-function routing (`callAgentFunction`) |
| `web/shell.js`, `web/app.css` | Chat page with an A2UI protocol inspector |

**Why a custom renderer?** So the demos need only Python and a browser, with no npm build. For production, use an official renderer from [google/A2UI](https://github.com/google/A2UI) (React, Angular, Lit, Flutter, SwiftUI) and register the insights catalog components there.

**Renderer tests:** `cd web && npm install && npm test` (jsdom, 11 renderer tests plus 2 for the MCP App view in `mcp_apps_vs_a2ui`).

## guard.py: ask instead of acting on words that flip the meaning

`guard.check(text, kinds, allow=(), known_filters=())` returns the first cue it finds, or `None`. Kinds: `negation` ("don't", "no longer"), `exception` ("except", "everything but", "but"), `condition` ("unless", "if"), `hypothetical` ("what if", "suppose"), `not_done` ("will", "draft", "quote", "expired"), and `filter` (a narrowing word such as "iOS" or "enterprise" when none of the demo's known filters is named). Each demo picks its kinds, lists the phrases its own reader already handles (`allow`), and replies with `guard.question(hold, example)` instead of acting. Practice cases are in `guard_cases.jsonl`; the before-and-after numbers on fresh held-out rounds are in the theme README's eval section.
