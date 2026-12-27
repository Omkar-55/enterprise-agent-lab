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
