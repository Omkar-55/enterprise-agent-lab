// Runs the MCP App view (tracker_app.html) in jsdom with a fake host, and
// checks the MCP Apps handshake and the tools/call round trip.
// Run from a2ui_kit/web (where jsdom is installed):
//   node --test ../../mcp_apps_vs_a2ui/tests/mcp_app_view.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../../a2ui_kit/web/package.json", import.meta.url));
const { JSDOM } = require("jsdom");
const html = readFileSync(new URL("../tracker_app.html", import.meta.url), "utf8");
const { result } = JSON.parse(readFileSync(new URL("./fixture_tool_result.json", import.meta.url)));

function boot() {
  const sent = [];
  let win;
  const parent = { postMessage: (msg) => sent.push(structuredClone(msg)) };
  const dom = new JSDOM(html, {
    runScripts: "dangerously",
    beforeParse(w) { win = w; Object.defineProperty(w, "parent", { value: parent }); },
  });
  const deliver = (data) => {
    const ev = new win.MessageEvent("message", { data });
    Object.defineProperty(ev, "source", { value: parent });
    win.dispatchEvent(ev);
  };
  return { dom, win, sent, deliver };
}

test("handshake: ui/initialize first, initialized after the host answers", async () => {
  const { sent, deliver } = boot();
  assert.equal(sent[0].method, "ui/initialize");
  assert.equal(sent[0].params.protocolVersion, "2026-01-26");
  deliver({ jsonrpc: "2.0", id: sent[0].id, result: { protocolVersion: "2026-01-26", hostCapabilities: {} } });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(sent[1].method, "ui/notifications/initialized");
});

test("renders the tool result and calls tools through the host", async () => {
  const { win, sent, deliver } = boot();
  deliver({ jsonrpc: "2.0", id: sent[0].id, result: {} });
  await new Promise((r) => setTimeout(r, 0));
  deliver({ jsonrpc: "2.0", method: "ui/notifications/tool-input", params: { arguments: { awb: "AWB7781200977" } } });
  deliver({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: result });
  const doc = win.document;
  assert.match(doc.querySelector("h2").textContent, /Wireless earbuds/);
  assert.match(doc.querySelector(".alert").textContent, /Address incomplete/);
  assert.ok(doc.getElementById("note"), "address field shown for an address exception");
  assert.ok(sent.some((m) => m.method === "ui/notifications/size-changed"));

  doc.getElementById("note").value = "Flat 402, Tower B";
  doc.getElementById("resched").click();
  const call = sent.at(-1);
  assert.equal(call.method, "tools/call");
  assert.equal(call.params.name, "reschedule_delivery");
  assert.equal(call.params.arguments.address_note, "Flat 402, Tower B");

  // Host answers with an error: the view shows it without the SDK prefix.
  deliver({ jsonrpc: "2.0", id: call.id, result: { isError: true, content: [{ type: "text", text: "Error executing tool reschedule_delivery: No attempts left" }] } });
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(doc.getElementById("msg").textContent, "No attempts left");
});
