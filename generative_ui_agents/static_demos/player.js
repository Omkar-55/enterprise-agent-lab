// Replays a recorded session through the same A2UI renderer the live demos use.
// No server and no model: every reply and every A2UI message was recorded from the real app
// in mock mode by build.py, and plays back in order. Only the recorded next step can play.
import { A2uiRenderer, markdown } from "./kit/renderer.js";

const DEMOS = ["roadmap_planner_agent", "experiment_readout_agent", "bank_reconciliation_agent", "workspace_composer_agent", "incident_war_room_agent"];
const REPO = "https://github.com/Omkar-55/enterprise-agent-lab/tree/main/generative_ui_agents/";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const log = $("#log");
const speed = new URLSearchParams(location.search).has("fast") ? 0 : 1; // ?fast for tests

function bubble(role, html) {
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  el.innerHTML = html;
  log.append(el);
  log.scrollTop = log.scrollHeight;
  return el;
}

function inspect(direction, payload, meta = "") {
  const item = document.createElement("details");
  item.className = `wire ${direction}`;
  const kind = Array.isArray(payload) ? payload.map((m) => Object.keys(m).find((k) => k !== "version")).join(", ") : Object.keys(payload).find((k) => k !== "version");
  item.innerHTML = `<summary><b>${direction === "in" ? "agent → UI" : "UI → agent"}</b> ${esc(kind || "")} <span class="meta">${esc(meta)}</span></summary><pre>${esc(JSON.stringify(payload, null, 2))}</pre>`;
  $("#inspector-log").prepend(item);
}

let session = null;
let i = 0;
let busy = false;

const renderer = new A2uiRenderer({
  mount: () => bubble("agent surface", ""),
  onAction: (a) => {
    if (busy || !session) return;
    const step = session.steps[i];
    const want = step?.user.action;
    const ctx = a.action.context || {};
    const idsMatch = want && Object.entries(step.user.context || {}).every(([k, v]) => typeof v !== "string" || !(k in ctx) || ctx[k] === v || k === "confirm");
    if (want && a.action.name === want && idsMatch) { play(); return; }
    bubble("agent note", `This is a recorded run, so only the recorded next step can play. Next in this recording: <b>${esc(nextLabel())}</b>. Use the button below, or run the demo yourself for the live version.`);
  },
  onFunctionCall: () => {},
});

function nextLabel() {
  const step = session.steps[i];
  if (!step) return "";
  return step.user.message ? `“${step.user.message}”` : step.user.label;
}

function update() {
  const n = session.steps.length;
  $("#progress").textContent = i < n ? `Step ${i + 1} of ${n}` : `All ${n} steps played`;
  const next = $("#next");
  next.disabled = busy || i >= n;
  next.textContent = i < n ? `Next: ${nextLabel()}` : "Done";
  $("#playall").disabled = busy || i >= n;
}

async function play() {
  if (busy || i >= session.steps.length) return;
  busy = true; update();
  const step = session.steps[i];
  if (step.user.message) bubble("user", esc(step.user.message));
  else { bubble("user", `▸ ${esc(step.user.label)}`); inspect("out", { action: { name: step.user.action, context: step.user.context } }, "recorded"); }
  const typing = bubble("agent typing", "<span></span><span></span><span></span>");
  await wait(450 * speed);
  typing.remove();
  if (step.reply) bubble("agent", markdown(step.reply));
  if (step.messages.length) { inspect("in", step.messages, "recorded · validated when recorded"); renderer.process(step.messages); }
  for (const ev of step.stream) {
    await wait(650 * speed);
    if (ev.reply) bubble("agent", markdown(ev.reply));
    if (ev.messages.length) { inspect("in", ev.messages, "recorded stream event"); renderer.process(ev.messages); }
  }
  log.scrollTop = log.scrollHeight;
  i += 1; busy = false; update();
}

async function playAll() {
  while (i < session.steps.length) { await play(); await wait(900 * speed); }
}

function restart() {
  for (const id of [...renderer.surfaces.keys()]) renderer.process([{ version: "1.0", deleteSurface: { surfaceId: id } }]);
  log.replaceChildren(); $("#inspector-log").replaceChildren();
  i = 0; start();
}

function start() {
  bubble("agent", markdown(session.greeting));
  update();
}

async function main() {
  const demo = new URLSearchParams(location.search).get("d");
  if (!DEMOS.includes(demo)) { location.replace("index.html"); return; }
  session = await (await fetch(`sessions/${demo}.json`)).json();
  document.title = `${session.title} · recorded run`;
  $("#title").textContent = session.title;
  $("#blurb").textContent = session.blurb;
  $("#live").href = REPO + demo;
  $("#next").addEventListener("click", play);
  $("#playall").addEventListener("click", playAll);
  $("#restart").addEventListener("click", restart);
  $("#toggle-inspector").addEventListener("click", () => document.body.classList.toggle("show-inspector"));
  start();
}
main();
