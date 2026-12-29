// Runs the deal-desk MCP App view (mcp_app.html) in jsdom with a fake host: handshake, the quote,
// a slider move that re-prices through tools/call and changes the approver, structure options, and the draft.
// Run from a2ui_kit/web (where jsdom is installed).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../../a2ui_kit/web/package.json", import.meta.url));
const { JSDOM } = require("jsdom");
const html = readFileSync(new URL("../mcp_app.html", import.meta.url), "utf8");
const fx = JSON.parse(readFileSync(new URL("./fixture_quote.json", import.meta.url)));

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

test("deal desk view: the screen changes as the rep acts (re-price, options, draft)", async () => {
  const { win, sent, deliver } = boot();
  assert.equal(sent[0].method, "ui/initialize");
  deliver({ jsonrpc: "2.0", id: sent[0].id, result: {} });
  await tick();
  assert.equal(sent[1].method, "ui/notifications/initialized");
  deliver({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: fx.list });
  const doc = win.document;
  const $ = (id) => doc.getElementById(id);
  assert.equal($("approver").textContent, "Account executive");
  assert.match($("chain").textContent, /own authority/);

  // Move the discount slider: the view re-prices and redraws with a new approver and chain
  $("disc").value = "25";
  $("disc").dispatchEvent(new win.Event("change"));
  const call = sent.at(-1);
  assert.equal(call.method, "tools/call");
  assert.equal(call.params.name, "price_deal");
  assert.equal(call.params.arguments.discount_pct, 25);
  assert.deepEqual(call.params.arguments.addons, ["analytics", "premium_support"]);
  deliver({ jsonrpc: "2.0", id: call.id, result: fx.d25 });
  await tick();
  assert.equal($("approver").textContent, "VP sales");
  assert.match($("chain").textContent, /Sales manager → VP sales/);
  assert.equal($("disc").value, "25");

  // Ask for structures, then use one: the view re-prices with that structure
  $("target").value = "25";
  $("options").click();
  const oc = sent.at(-1);
  assert.equal(oc.params.name, "structure_options");
  assert.equal(oc.params.arguments.target_pct, 25);
  deliver({ jsonrpc: "2.0", id: oc.id, result: { structuredContent: { target_pct: 25, current_approver: "VP sales", options: [
    { term_years: 3, payment: "annual", discount_pct: 19, effective_discount_pct: 25.9, acv: "₹52,74,000", margin_pct: 61.2, approver: "Sales manager" }] } } });
  await tick();
  assert.match($("opts").textContent, /3 yr, annual/);
  $("opts").querySelector("button.use").click();
  const use = sent.at(-1);
  assert.equal(use.params.name, "price_deal");
  assert.deepEqual([use.params.arguments.term_years, use.params.arguments.discount_pct], [3, 19]);
  deliver({ jsonrpc: "2.0", id: use.id, result: fx.d25 });
  await tick();

  // Draft the approval request
  $("customer").value = "Northwind Foods";
  $("submit").click();
  const sub = sent.at(-1);
  assert.equal(sub.params.name, "submit_for_approval");
  assert.equal(sub.params.arguments.customer, "Northwind Foods");
  deliver({ jsonrpc: "2.0", id: sub.id, result: { structuredContent: { ok: false, problems: ["Write why this deal needs VP sales approval (a sentence or two)."], approvers: ["Sales manager", "VP sales"], summary: "Not ready: Write why this deal needs VP sales approval (a sentence or two)." } } });
  await tick();
  assert.match($("msg").textContent, /Not ready/);
  assert.equal($("msg").className, "msg err");

  // A tool error is shown, not swallowed
  $("disc").dispatchEvent(new win.Event("change"));
  const e = sent.at(-1);
  deliver({ jsonrpc: "2.0", id: e.id, result: { isError: true, content: [{ type: "text", text: "Error executing tool price_deal: Discount must be between 0 and 50 percent." }] } });
  await tick();
  assert.equal($("msg").textContent, "Discount must be between 0 and 50 percent.");
});
