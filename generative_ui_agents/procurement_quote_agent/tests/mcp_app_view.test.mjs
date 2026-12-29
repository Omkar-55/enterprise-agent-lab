// Runs the quote-desk MCP App view (mcp_app.html) in jsdom with a fake host:
// handshake, rendering the comparison, re-scoring with new weights, and the award draft.
// Run from a2ui_kit/web (where jsdom is installed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../../a2ui_kit/web/package.json", import.meta.url));
const { JSDOM } = require("jsdom");
const html = readFileSync(new URL("../mcp_app.html", import.meta.url), "utf8");
const result = JSON.parse(readFileSync(new URL("./fixture_comparison.json", import.meta.url)));

function boot() {
  const sent = [];
  let win;
  const parent = { postMessage: (msg) => sent.push(structuredClone(msg)) };
  new JSDOM(html, { runScripts: "dangerously", beforeParse(w) { win = w; Object.defineProperty(w, "parent", { value: parent }); } });
  const deliver = (data) => {
    const ev = new win.MessageEvent("message", { data });
    Object.defineProperty(ev, "source", { value: parent });
    win.dispatchEvent(ev);
  };
  return { win, sent, deliver };
}
const tick = () => new Promise((r) => setTimeout(r, 0));

test("quote desk view: handshake, comparison, re-score and award through tools/call", async () => {
  const { win, sent, deliver } = boot();
  assert.equal(sent[0].method, "ui/initialize");
  deliver({ jsonrpc: "2.0", id: sent[0].id, result: {} });
  await tick();
  assert.equal(sent[1].method, "ui/notifications/initialized");
  deliver({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: result });
  const doc = win.document;
  assert.match(doc.querySelector("h2").textContent, /RFQ-2026-118/);
  assert.match(doc.querySelector(".best").parentElement.textContent, /Nimbus Systems/);
  assert.match(doc.querySelector("tr.out .why").textContent, /Fails:/);

  doc.getElementById("w_price").value = "100";
  doc.getElementById("rescore").click();
  const call = sent.at(-1);
  assert.equal(call.method, "tools/call");
  assert.equal(call.params.name, "compare_quotes");
  assert.equal(call.params.arguments.price, 100);
  deliver({ jsonrpc: "2.0", id: call.id, result });
  await tick();

  doc.getElementById("vendor").value = "lumen";
  doc.getElementById("award").click();
  const award = sent.at(-1);
  assert.equal(award.params.name, "prepare_award");
  assert.equal(award.params.arguments.vendor, "lumen");
  deliver({ jsonrpc: "2.0", id: award.id, result: { structuredContent: { ok: false, problems: ["Write a justification of at least 30 characters."], approvers: [], summary: "" } } });
  await tick();
  assert.match(doc.getElementById("msg").textContent, /justification/);
  assert.equal(doc.getElementById("msg").className, "msg err");
});
