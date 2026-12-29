// Chat shell shared by the demos: a conversation pane where agent surfaces
// render inline, and an inspector that shows every A2UI message on the wire.
import { A2uiRenderer, markdown } from "./renderer.js";

const $ = (sel) => document.querySelector(sel);
const sessionId = crypto.randomUUID();
const log = $("#log");
const inspector = $("#inspector-log");
const form = $("#composer");
const input = $("#prompt");

function bubble(role, html) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  el.innerHTML = html;
  log.append(el);
  log.scrollTop = log.scrollHeight;
  return el;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
}

function inspect(direction, payload, meta = "") {
  const item = document.createElement("details");
  item.className = `wire ${direction}`;
  const kind = Array.isArray(payload) ? payload.map((m) => Object.keys(m).find((k) => k !== "version")).join(", ") : Object.keys(payload).find((k) => k !== "version");
  item.innerHTML = `<summary><b>${direction === "in" ? "agent → UI" : "UI → agent"}</b> ${escapeHtml(kind || "")} <span class="meta">${escapeHtml(meta)}</span></summary><pre>${escapeHtml(JSON.stringify(payload, null, 2))}</pre>`;
  inspector.prepend(item);
}

const renderer = new A2uiRenderer({
  mount: () => {
    const holder = bubble("agent surface", "");
    return holder;
  },
  onAction: (action, dataModel) => {
    inspect("out", action);
    const note = action.action.userMessage;
    if (note) bubble("user", escapeHtml(note));
    send({ action, dataModel });
  },
  // A2UI 1.0 agent functions: quick request/response, no chat bubbles.
  onFunctionCall: async (call) => {
    inspect("out", call);
    try {
      const res = await fetch("/api/turn", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ sessionId, rpc: call }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail?.error || data.detail || res.statusText);
      inspect("in", data.messages, "function result");
      renderer.process(data.messages);
    } catch (err) {
      renderer.process([{ version: "1.0", agentFunctionResponse: {
        functionCallId: call.callAgentFunction.functionCallId, error: { code: "TRANSPORT_ERROR", message: err.message } } }]);
    }
  },
});

async function send(body) {
  form.querySelector("button").disabled = true;
  const typing = bubble("agent typing", "<span></span><span></span><span></span>");
  try {
    const res = await fetch("/api/turn", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ sessionId, ...body }),
    });
    const data = await res.json();
    typing.remove();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    if (data.reply) bubble("agent", markdown(data.reply));
    if (data.messages?.length) {
      const t = data.trace || {};
      inspect("in", data.messages, `${t.provider || ""} ${t.model || ""} · ${t.uiMode || ""} · valid ✓ ${t.latencyMs ?? ""}ms`);
      renderer.process(data.messages);
    }
    if (data.trace?.notes?.length) data.trace.notes.forEach((n) => inspect("in", { note: n }, "agent note"));
    if (data.stream) listen();
    $("#provider").textContent = `${data.trace?.provider || "?"} · ${data.trace?.model || ""}`;
  } catch (err) {
    typing.remove();
    bubble("agent error", `Something went wrong: ${escapeHtml(err.message)}`);
  } finally {
    form.querySelector("button").disabled = false;
    log.scrollTop = log.scrollHeight;
  }
}

// Long-running work: the agent streams further turns as server-sent events until {done: true}.
let stream = null;
function listen() {
  stream?.close();
  stream = new EventSource(`/api/stream?sessionId=${encodeURIComponent(sessionId)}`);
  stream.onmessage = (e) => {
    const data = JSON.parse(e.data);
    if (data.done || data.error) {
      stream.close(); stream = null;
      if (data.error) bubble("agent error", `Something went wrong: ${escapeHtml(data.error)}`);
      return;
    }
    if (data.reply) bubble("agent", markdown(data.reply));
    if (data.messages?.length) { inspect("in", data.messages, "streamed · valid ✓"); renderer.process(data.messages); }
    log.scrollTop = log.scrollHeight;
  };
  stream.onerror = () => { stream?.close(); stream = null; };
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  bubble("user", escapeHtml(text));
  input.value = "";
  send({ message: text });
});

// Example chips send straight away, so a first-time visitor sees the agent respond to one click.
document.querySelectorAll("[data-example]").forEach((b) =>
  b.addEventListener("click", () => { input.value = b.dataset.example; form.requestSubmit(); }),
);
// On a phone the inspector would push the chat off screen; keep it behind its button there.
if (window.innerWidth < 640) document.body.classList.remove("show-inspector");

$("#toggle-inspector")?.addEventListener("click", () => document.body.classList.toggle("show-inspector"));

fetch("/api/info").then((r) => r.json()).then((info) => {
  $("#provider").textContent = `${info.provider} · ${info.model}`;
  if (info.greeting) bubble("agent", markdown(info.greeting));
});
