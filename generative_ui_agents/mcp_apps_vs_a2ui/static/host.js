// Host page: an MCP Apps host on the left, an A2UI renderer on the right.
import { A2uiRenderer, markdown } from "/kit/renderer.js";

const $ = (s) => document.querySelector(s);
const sessionId = crypto.randomUUID();
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
const post = async (url, body) => {
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
};
function wire(box, label, payload) {
  const el = document.createElement("details");
  el.className = "wire";
  el.innerHTML = `<summary><b>${esc(label)}</b></summary><pre>${esc(JSON.stringify(payload, null, 2))}</pre>`;
  $(box).prepend(el);
}
const sizes = { html: 0, a2ui: 0 };
const showSizes = () => { $("#sizes").textContent = `UI payload: MCP App HTML ${sizes.html.toLocaleString()} bytes · A2UI JSON ${sizes.a2ui.toLocaleString()} bytes`; };

// ------------------------------------------------------------ A2UI pane
const a2ui = new A2uiRenderer({
  mount: () => { const el = document.createElement("div"); $("#a2ui-stage").append(el); return el; },
  onAction: (action, dm) => { wire("#a2ui-wire", "UI → agent: action " + action.action.name, action); turn({ action, dataModel: dm }); },
});
async function turn(body) {
  const d = await post("/api/turn", { sessionId, ...body });
  if (d.messages.length) {
    wire("#a2ui-wire", "agent → UI: " + d.messages.map((m) => Object.keys(m).find((k) => k !== "version")).join(", "), d.messages);
    a2ui.process(d.messages);
    const created = d.messages.filter((m) => m.createSurface);
    if (created.length) { sizes.a2ui = new TextEncoder().encode(JSON.stringify(created)).length; showSizes(); }
  }
  if (d.reply) {
    const n = document.createElement("div");
    n.className = "msg agent"; n.innerHTML = markdown(d.reply);
    $("#a2ui-stage").append(n);
  }
}

// ------------------------------------------------------------ MCP Apps pane
let frame = null;
let pendingInput = null;
function hostSend(msg) { frame?.contentWindow.postMessage({ jsonrpc: "2.0", ...msg }, "*"); }

window.addEventListener("message", async (e) => {
  if (!frame || e.source !== frame.contentWindow) return; // only our sandboxed view
  const m = e.data || {};
  wire("#mcp-wire", `view → host: ${m.method || "response"}`, m);
  if (m.method === "ui/initialize") {
    hostSend({ id: m.id, result: { protocolVersion: "2026-01-26", hostCapabilities: { serverTools: {} },
      hostInfo: { name: "enterprise-agent-lab demo host", version: "1.0.0" }, hostContext: { theme: "light", locale: "en-IN" } } });
  } else if (m.method === "ui/notifications/initialized" && pendingInput) {
    // The spec: nothing goes to the view before `initialized`.
    const { args, result } = pendingInput; pendingInput = null;
    for (const msg of [{ method: "ui/notifications/tool-input", params: { arguments: args } },
                       { method: "ui/notifications/tool-result", params: result }]) {
      wire("#mcp-wire", `host → view: ${msg.method}`, msg); hostSend(msg);
    }
  } else if (m.method === "tools/call") {
    try {
      const result = await post("/api/mcp/call", m.params);
      wire("#mcp-wire", "host → view: tools/call result", result); hostSend({ id: m.id, result });
    } catch (err) { hostSend({ id: m.id, error: { code: -32000, message: err.message } }); }
  } else if (m.method === "ui/notifications/size-changed") {
    frame.style.height = `${Math.min(m.params.height + 4, 1400)}px`;
  }
});

async function openMcpApp(awb) {
  const d = await post("/api/mcp/open", { awb });
  wire("#mcp-wire", `host: resources/read ${d.resourceUri} (${d.mimeType})`, { resourceUri: d.resourceUri, mimeType: d.mimeType, htmlBytes: d.htmlBytes });
  if (d.error) { $("#mcp-stage").innerHTML = `<p class="note">${esc(d.error)}</p>`; return; }
  sizes.html = d.htmlBytes; showSizes();
  pendingInput = { args: d.arguments, result: d.result };
  frame = document.createElement("iframe");
  frame.setAttribute("sandbox", "allow-scripts"); // opaque origin: no cookies, no parent DOM
  frame.setAttribute("title", "MCP App: shipment tracker");
  frame.srcdoc = d.html;
  $("#mcp-stage").replaceChildren(frame);
}

async function open(awb) {
  $("#a2ui-stage").replaceChildren();
  a2ui.surfaces.clear();
  await Promise.all([openMcpApp(awb), turn({ message: awb })]);
}

$("#lookup").addEventListener("submit", (e) => { e.preventDefault(); open($("#awb").value.trim()); });
document.querySelectorAll("[data-awb]").forEach((b) => b.addEventListener("click", () => { $("#awb").value = b.dataset.awb; open(b.dataset.awb); }));
