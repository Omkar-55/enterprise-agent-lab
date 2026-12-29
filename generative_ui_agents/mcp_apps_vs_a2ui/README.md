# MCP Apps vs A2UI: one delivery desk, two UI protocols

The same parcel-carrier use case shown two ways, side by side, from **one MCP server**:

- **Left, MCP Apps:** the server ships its own HTML page (`ui://delivery-desk/tracker`). The host shows it in a sandboxed iframe and relays JSON-RPC messages between the page and the server.
- **Right, A2UI:** the host takes the same tool result and turns it into [A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/) JSON, drawn with the host's own components.

Fix a missed delivery in one pane, then open the shipment again: the other pane sees the change, because both call the same tools.

![The same delivery exception as an MCP App (left) and as A2UI (right)](docs/screenshot.png)

*The same delivery exception as an MCP App (left) and as A2UI (right). Captured from the running app in mock mode, without a model.*

## The use case

A courier missed a delivery or can't find the address. The customer (or a support agent) wants to see what happened and fix it: pick a new day and slot, add the missing flat number, or send the parcel to a pickup locker. Business rules live in the MCP server: no Sunday deliveries, three attempts at most, address detail required for address exceptions, and no lockers for cash-on-delivery parcels.

| AWB | Situation |
|---|---|
| AWB7781200341 | Missed delivery, customer not home |
| AWB7781200977 | Address incomplete after two attempts, cash on delivery (locker refused) |
| AWB7781201105 | On the way, nothing to do |

## Architecture

```mermaid
flowchart LR
    subgraph Server["MCP server (mcp_server.py)"]
      T1[get_shipment<br/>_meta.ui.resourceUri]
      T2[reschedule_delivery]
      T3[redirect_to_pickup]
      R[ui://delivery-desk/tracker<br/>text/html;profile=mcp-app]
    end
    subgraph Host["Host (app.py + host.js)"]
      C[MCP client]
      B[postMessage bridge]
      A[A2UI adapter]
      RD[A2UI renderer]
    end
    C <--> Server
    C --> B --> IF[Sandboxed iframe<br/>server's HTML]
    IF -- tools/call --> B
    C --> A --> RD
    RD -- A2UI action --> A
```

**MCP Apps message flow** (what the inspector under the left pane shows): `resources/read` → iframe loads → view sends `ui/initialize` → host answers → view sends `ui/notifications/initialized` → host sends `ui/notifications/tool-input` and `ui/notifications/tool-result` → view calls `tools/call` → host relays it to the MCP server → view reports `ui/notifications/size-changed`.

**A2UI message flow** (right pane): host calls the same `get_shipment` tool → builds `createSurface` → user presses Reschedule → `action` → host calls `reschedule_delivery` → new surface.

## Run it

```bash
cd generative_ui_agents/mcp_apps_vs_a2ui
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --port 8105
```

Open http://localhost:8105 and click **Missed delivery**. No API key needed: this demo is about the UI protocols, not the model.

The MCP server also runs on its own over stdio, so you can add it to any MCP host:

```bash
python mcp_server.py
```

In a host that supports MCP Apps, `get_shipment` shows the tracker page; in one that doesn't, it returns the same data as JSON text.

### Tests

```bash
pip install pytest httpx
pytest -q tests
```

5 Python tests: the tool declares its UI and the resource has the MCP Apps MIME type and no external scripts; no Sunday dates; the MCP Apps host path (open, CSP injected, relay a reschedule, state shared with the A2UI side); the A2UI path with the cash-on-delivery and address rules; unknown AWB and blocked tools. Two jsdom tests run `tracker_app.html` against a fake host to check the handshake order and the `tools/call` round trip (`cd ../a2ui_kit/web && npm install && npm test`).

## What the side-by-side shows

Measured in this demo for the first shipment:

| | MCP Apps | A2UI |
|---|---|---|
| What travels | A whole HTML page with its own CSS and JS (about 6.8 KB) | JSON components and data (about 4.1 KB) |
| Who decides the look | The server author (this one is serif and brown on purpose) | The host's design system |
| Code running in the host | Yes: server-written JavaScript, isolated in an iframe | No: data only, drawn by host code |
| How actions reach the server | View sends `tools/call`; host relays it | Host gets an A2UI `action` and calls the tool itself |
| Security work for the host | Sandbox, CSP, origin checks, a JSON-RPC bridge | Validate JSON against a catalog |
| Freedom for the server | Anything HTML can do: maps, canvas, custom widgets | Only what the host's catalogs offer |
| Works across web, mobile, chat | Wherever a web view can run | Any platform with a renderer (web, Flutter, SwiftUI…) |
| Fallback without support | Tool still returns JSON text | Host shows text, or the agent sends text |

**PM take:**

- Choose **MCP Apps** when you're a third party shipping a rich, branded widget into many hosts you don't control, and the UI is part of your product (a booking calendar, a map, a configurator).
- Choose **A2UI** when you own the host and care about one look, accessibility and safety across many agents and surfaces (banking, insurance, internal tools), or when the UI should be generated per conversation.
- They aren't exclusive. This demo's host does both, and an A2UI host can still call tools on MCP servers, as the right pane does.

**Risks to watch**

| Risk | Where | Mitigation here |
|---|---|---|
| UI impersonation (a server page that looks like your login screen) | MCP Apps | Sandboxed iframe with an opaque origin, restrictive CSP, visible frame label |
| Server JavaScript misbehaving | MCP Apps | No network (`connect-src 'none'`), no external scripts, host relays only tools marked visible to apps |
| Model-generated components out of policy | A2UI | Catalog validation with `a2ui-core` |
| Two UIs drifting apart | Both | One set of MCP tools is the source of truth |

**Simplifications:** the spec asks web hosts to put the view behind a separate-origin sandbox proxy. This demo uses a `srcdoc` iframe with `sandbox="allow-scripts"` (an opaque origin) and injects the default CSP as a meta tag. That's enough to show the protocol, not a production host.

## Files

| File | Role |
|---|---|
| `shipments.py` | Shipments, delivery days and the business rules |
| `mcp_server.py` | MCP server: three tools and the `ui://` resource |
| `tracker_app.html` | The MCP App view, with a small postMessage JSON-RPC bridge |
| `a2ui_adapter.py` | Same tool result as an A2UI surface |
| `app.py` | Host: MCP client, MCP Apps endpoints, A2UI agent |
| `static/index.html`, `static/host.js` | Two-pane page, iframe bridge and A2UI renderer |
