// Runs the access-review MCP App view (mcp_app.html) in jsdom with a fake host:
// handshake, rendering the review, a decision button and certify going through tools/call.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../../a2ui_kit/web/package.json", import.meta.url));
const { JSDOM } = require("jsdom");
const html = readFileSync(new URL("../mcp_app.html", import.meta.url), "utf8");
const result = JSON.parse(readFileSync(new URL("./fixture_review.json", import.meta.url)));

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

test("access review view: renders rows and sends decisions through tools/call", async () => {
  const { win, sent, deliver } = boot();
  assert.equal(sent[0].method, "ui/initialize");
  deliver({ jsonrpc: "2.0", id: sent[0].id, result: {} });
  await tick();
  deliver({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: result });
  const doc = win.document;
  assert.match(doc.querySelector("h2").textContent, /access review/);
  assert.equal(doc.querySelectorAll(".person").length, 9);
  assert.ok(doc.querySelector(".tag.review"), "judgment calls are marked");

  doc.querySelector('button[data-p="ishaan"][data-a="treasury_release"][data-d="keep"]').click();
  const call = sent.at(-1);
  assert.equal(call.params.name, "decide_access");
  assert.deepEqual(call.params.arguments, { person: "ishaan", access: "treasury_release", decision: "keep" });
  deliver({ jsonrpc: "2.0", id: call.id, result: { structuredContent: { ok: false, message: "Revoke one of them, or use Keep with control.", review: result.structuredContent } } });
  await tick();
  assert.match(doc.getElementById("msg").textContent, /Keep with control/);
  assert.equal(doc.getElementById("msg").className, "msg err");

  doc.getElementById("certify").click();
  const cert = sent.at(-1);
  assert.equal(cert.params.name, "certify");
});
