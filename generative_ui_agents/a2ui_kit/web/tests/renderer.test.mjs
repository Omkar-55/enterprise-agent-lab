// Renderer tests in jsdom: run with `npm install && npm test` in a2ui_kit/web.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body></body>");
globalThis.document = dom.window.document;
// Node 22 already has a read-only global navigator.
const { A2uiRenderer, markdown, getPath, setPath } = await import("../renderer.js");

const fixture = JSON.parse(readFileSync(new URL("./fixture_claim_form.json", import.meta.url)));

function setup() {
  const actions = [];
  const r = new A2uiRenderer({
    mount: () => { const el = document.createElement("div"); document.body.append(el); return el; },
    onAction: (a, dm) => actions.push({ a, dm }),
  });
  return { r, actions };
}

const typeInto = (el, value) => { el.value = value; el.dispatchEvent(new dom.window.Event("input")); };

test("json pointer helpers", () => {
  const o = {};
  setPath(o, "/a/b/0", "x");
  assert.deepEqual(o, { a: { b: ["x"] } });
  assert.equal(getPath(o, "/a/b/0"), "x");
});

test("markdown escapes html", () => {
  assert.equal(markdown("## Hi <b>"), "<h3>Hi &lt;b&gt;</h3>");
  assert.match(markdown("- one\n- two"), /<ul><li>one<\/li><li>two<\/li><\/ul>/);
});

test("renders the generated claim form with prefilled values", () => {
  const { r } = setup();
  r.process(fixture);
  const surface = document.querySelector(".a2ui-surface");
  assert.ok(surface.querySelector('[data-component-id="root"]'));
  const policy = surface.querySelector('[data-component-id="f_policy_number"] input');
  assert.equal(policy.value, "MTR-2291-4410");
  const injuriesNo = surface.querySelector('[data-component-id="f_injuries"] input[value="no"]');
  assert.equal(injuriesNo.checked, true);
  assert.match(surface.querySelector('[data-component-id="badge"]').textContent, /details captured/);
});

test("submit stays disabled until required checks pass, then sends an action", () => {
  const { r, actions } = setup();
  const msgs = structuredClone(fixture);
  msgs[0].createSurface.surfaceId = "claim-x";
  r.process(msgs);
  const s = document.querySelector('[data-surface-id="claim-x"]');
  const button = s.querySelector('[data-component-id="submit"] button');
  assert.equal(button.disabled, true);

  typeInto(s.querySelector('[data-component-id="f_contact_phone"] input'), "12345");
  assert.match(s.querySelector('[data-component-id="f_contact_phone"] .a2ui-error').textContent, /10-digit/);
  typeInto(s.querySelector('[data-component-id="f_contact_phone"] input'), "9876543210");
  const yes = s.querySelector('[data-component-id="f_vehicle_drivable"] input[value="yes"]');
  yes.checked = true;
  yes.dispatchEvent(new dom.window.Event("change"));
  assert.equal(button.disabled, false, s.querySelector('[data-component-id="submit"] .a2ui-hint').textContent);

  button.click();
  assert.equal(actions.length, 1);
  const { action } = actions[0].a;
  assert.equal(action.name, "submit_details");
  assert.equal(action.surfaceId, "claim-x");
  assert.equal(action.context.claim.contact_phone, "9876543210");
  assert.deepEqual(action.context.claim.vehicle_drivable, ["yes"]);
  assert.equal(action.userMessage, "Submitted claim details");
});

test("updateDataModel re-renders bound values; deleteSurface removes it", () => {
  const { r } = setup();
  r.process([
    { version: "1.0", createSurface: { surfaceId: "k", catalogId: "x", components: [
      { id: "root", component: "Column", children: ["t", "list"] },
      { id: "t", component: "Text", text: { "@call": "formatString", args: { value: "Hello ${/name}" } } },
      { id: "list", component: "List", children: { path: "/rows", componentId: "row" } },
      { id: "row", component: "Text", text: { "@path": "label" } },
    ], dataModel: { name: "Omi", rows: [{ label: "a" }] } } },
  ]);
  const el = document.querySelector('[data-surface-id="k"]');
  assert.equal(el.querySelector('[data-component-id="t"]').textContent, "Hello Omi");
  r.process([{ version: "1.0", updateDataModel: { surfaceId: "k", path: "/rows", value: [{ label: "a" }, { label: "b" }] } }]);
  assert.equal(el.querySelectorAll('[data-component-id="row"]').length, 2);
  r.process([{ version: "1.0", deleteSurface: { surfaceId: "k" } }]);
  assert.equal(document.querySelector('[data-surface-id="k"]'), null);
});

test("insights catalog: KPI tile and data table", () => {
  const { r } = setup();
  r.process([{ version: "1.0", createSurface: { surfaceId: "i", catalogId: "x", components: [
    { id: "root", component: "Row", children: ["k", "t"] },
    { id: "k", component: "KpiTile", label: "Revenue", value: "₹4.2 Cr", delta: "+8% vs Q3", trend: "up" },
    { id: "t", component: "DataTable", columns: [{ key: "r", label: "Region" }, { key: "v", label: "Revenue", format: "currency" }], rows: { "@path": "/rows" } },
  ], dataModel: { rows: [{ r: "South", v: 1200000 }] } } }]);
  const el = document.querySelector('[data-surface-id="i"]');
  assert.match(el.querySelector(".kpi-delta").textContent, /▲ \+8% vs Q3/);
  assert.equal(el.querySelectorAll("tbody tr").length, 1);
  assert.match(el.querySelector("tbody td.num").textContent, /12,00,000|1,200,000/);
});

const sales = JSON.parse(readFileSync(new URL("./fixture_sales_insight.json", import.meta.url)));

test("sales surface: mixed catalogs, bound chart spec, tabs and filter action", async () => {
  const specs = [];
  globalThis.vegaEmbed = async (el, spec) => { specs.push(spec); };
  const { r, actions } = setup();
  r.process(sales);
  const s = document.querySelector('[data-surface-id="insight-1"]');
  assert.equal(specs.length, 1);
  assert.equal(specs[0].data.values.length, 8); // 4 regions x (current, last year)
  assert.match(s.querySelector('[data-component-id="k_total"] .kpi-value').textContent, /₹/);
  assert.equal(s.querySelectorAll(".a2ui-tab").length, 2);
  s.querySelectorAll(".a2ui-tab")[1].click();
  assert.equal(s.querySelectorAll(".a2ui-table tbody tr").length, 4);

  const south = s.querySelector('[data-component-id="f_region"] input[value="South"]');
  south.checked = true;
  south.dispatchEvent(new dom.window.Event("change"));
  s.querySelector('[data-component-id="apply"] button').click();
  assert.deepEqual(actions.at(-1).a.action.context.query.region, ["South"]);
  assert.equal(actions.at(-1).a.action.name, "apply_filters");

  r.process([{ version: "1.0", updateDataModel: { surfaceId: "insight-1", path: "/kpi/total", value: "₹1.00 Cr" } }]);
  assert.equal(s.querySelector('[data-component-id="k_total"] .kpi-value').textContent, "₹1.00 Cr");
  delete globalThis.vegaEmbed;
});

const refund = JSON.parse(readFileSync(new URL("./fixture_refund.json", import.meta.url)));

test("refund queue: List template renders one card per ticket with item-relative actions", () => {
  const { r, actions } = setup();
  r.process(refund.queue);
  const s = document.querySelector('[data-surface-id="queue-1"]');
  const buttons = s.querySelectorAll('[data-component-id="item_btn"] button');
  assert.equal(buttons.length, 5);
  buttons[3].click();
  assert.equal(actions.at(-1).a.action.name, "review_ticket");
  assert.equal(actions.at(-1).a.action.context.ticket_id, "TCK-9104");
});

test("refund card: Approve disables above the approver limit", () => {
  const { r, actions } = setup();
  r.process(refund.card);
  const s = document.querySelector('[data-surface-id="refund-2"]');
  const approve = s.querySelector('[data-component-id="approve"] button');
  assert.equal(approve.disabled, false);
  typeInto(s.querySelector('[data-component-id="d_amount"] input'), "18999");
  assert.equal(approve.disabled, true);
  assert.match(s.querySelector('[data-component-id="approve"] .a2ui-hint').textContent, /limit/);
  s.querySelector('[data-component-id="escalate"] button').click();
  assert.equal(actions.at(-1).a.action.name, "escalate");
  assert.equal(Number(actions.at(-1).a.action.context.decision.amount), 18999);
});

const loan = JSON.parse(readFileSync(new URL("./fixture_loan.json", import.meta.url)));

test("loan: agent functions route via callAgentFunction, one in flight per function", () => {
  const calls = [];
  const r = new A2uiRenderer({
    mount: () => { const el = document.createElement("div"); document.body.append(el); return el; },
    onAction: () => {},
    onFunctionCall: (m) => calls.push(m),
  });
  r.process(loan);
  const s = document.querySelector('[data-surface-id="loan-1"]');
  const names = calls.map((c) => c.callAgentFunction.callFunction["@call"]).sort();
  assert.deepEqual(names, ["checkAffordability", "quoteEmi", "quoteSummary"]);
  const emiCall = calls.find((c) => c.callAgentFunction.callFunction["@call"] === "quoteEmi").callAgentFunction;
  assert.deepEqual(emiCall.callFunction.args, { product: "pl_standard", amount: 500000, tenureMonths: 36 });
  assert.match(emiCall.callFunction.catalogId, /lending/);
  const review = s.querySelector('[data-component-id="review"] button');
  assert.equal(review.disabled, true); // affordability still pending
  assert.match(s.querySelector('[data-component-id="review"] .a2ui-hint').textContent, /Checking/);

  const respond = (name, value) => {
    const c = calls.find((x) => x.callAgentFunction.callFunction["@call"] === name && !x.done);
    c.done = true;
    r.process([{ version: "1.0", agentFunctionResponse: { functionCallId: c.callAgentFunction.functionCallId, value } }]);
  };
  respond("quoteEmi", "₹16,429 / month");
  respond("checkAffordability", { valid: true });
  assert.equal(s.querySelector('[data-component-id="emi_tile"] .kpi-value').textContent, "₹16,429 / month");
  assert.equal(review.disabled, false);

  // Drag the amount slider twice quickly: one new call goes out, the second waits.
  const before = calls.length;
  const slider = s.querySelector('[data-component-id="amount"] input');
  typeInto(slider, "600000");
  typeInto(slider, "700000");
  const emiCalls = calls.slice(before).filter((c) => c.callAgentFunction.callFunction["@call"] === "quoteEmi");
  assert.equal(emiCalls.length, 1);
  assert.equal(s.querySelector('[data-component-id="emi_tile"] .kpi-value').textContent, "₹16,429 / month"); // last value kept
  respond("quoteEmi", "₹19,715 / month");
  const queued = calls.slice(before).filter((c) => c.callAgentFunction.callFunction["@call"] === "quoteEmi");
  assert.equal(queued.length, 2);
  assert.equal(queued[1].callAgentFunction.callFunction.args.amount, 700000);
});

const workspace = JSON.parse(readFileSync(new URL("./fixture_workspace.json", import.meta.url)));

test("model-written workspace: templated cards with formatString over relative paths", () => {
  const { r, actions } = setup();
  r.process(workspace);
  const s = document.querySelector('[data-surface-id="ws-1"]');
  const heads = [...s.querySelectorAll('[data-component-id="esc_head"]')].map((e) => e.textContent);
  assert.equal(heads.length, 5);
  assert.match(heads[0], /ESC-3391 · Missing items/);
  s.querySelectorAll('[data-component-id="assign"] button')[2].click();
  assert.deepEqual(actions.at(-1).a.action.context, { id: "ESC-3387" });
});

const service = JSON.parse(readFileSync(new URL("./fixture_service_inbox.json", import.meta.url)));

test("approver inbox: each templated card keeps its own comment and request id", () => {
  const { r, actions } = setup();
  r.process(service.inbox);
  const s = document.querySelector('[data-surface-id="inbox-3"]');
  const comments = s.querySelectorAll('[data-component-id="i_comment"] input');
  assert.equal(comments.length, 2);
  typeInto(comments[1], "Refresh is due in March");
  s.querySelectorAll('[data-component-id="reject"] button')[1].click();
  const ctx = actions.at(-1).a.action.context;
  assert.equal(actions.at(-1).a.action.name, "reject");
  assert.equal(ctx.request_id, "REQ-1002");
  assert.equal(ctx.comment, "Refresh is due in March");
  assert.equal(ctx.actor, "arjun");
  assert.equal(comments[0].value, "");
});
