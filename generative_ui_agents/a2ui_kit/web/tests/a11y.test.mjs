// Keyboard and screen-reader checks for the shared renderer, run over every fixture.
// Every demo draws through this renderer, so these hold for all of them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><body></body>");
globalThis.document = dom.window.document;
const { A2uiRenderer } = await import("../renderer.js");
const dir = new URL("./", import.meta.url);
const fixtures = readdirSync(dir).filter((f) => f.startsWith("fixture_") && f.endsWith(".json"));

function render(file) {
  globalThis.vegaEmbed = async () => {};
  document.body.replaceChildren();
  const r = new A2uiRenderer({ mount: () => { const el = document.createElement("div"); document.body.append(el); return el; }, onAction: () => {} });
  const raw = JSON.parse(readFileSync(new URL(file, dir)));
  // Some fixtures hold several message lists (one per surface); render each in turn.
  for (const msgs of Array.isArray(raw) ? [raw] : Object.values(raw)) r.process(msgs);
  return { r, body: document.body };
}

const name = (el) => {
  const by = el.getAttribute("aria-labelledby");
  if (by) return by.split(" ").map((id) => document.getElementById(id)?.textContent || "").join(" ").trim();
  return (el.getAttribute("aria-label") || el.closest("label")?.textContent || el.textContent || "").trim();
};

for (const f of fixtures) {
  test(`${f}: every control has an accessible name and every reference resolves`, () => {
    const { body } = render(f);
    const surfaces = body.querySelectorAll(".a2ui-surface");
    assert.ok(surfaces.length > 0);
    surfaces.forEach((s) => { assert.equal(s.getAttribute("role"), "region"); assert.ok(s.getAttribute("aria-label")); });
    for (const el of body.querySelectorAll("button, input, textarea, select, [role=tab], [role=img], [role=group]")) {
      if (el.type === "radio" || el.type === "checkbox") assert.ok(el.closest("label")?.textContent.trim(), `${f}: unlabelled ${el.type}`);
      else assert.ok(name(el), `${f}: no accessible name on <${el.tagName.toLowerCase()} ${el.className}>`);
    }
    for (const el of body.querySelectorAll("[aria-describedby], [aria-labelledby], [aria-controls]")) {
      for (const attr of ["aria-describedby", "aria-labelledby", "aria-controls"]) {
        for (const id of (el.getAttribute(attr) || "").split(" ").filter(Boolean)) assert.ok(document.getElementById(id), `${f}: ${attr}=${id} points nowhere`);
      }
    }
    const ids = [...body.querySelectorAll("[id]")].map((e) => e.id);
    assert.equal(new Set(ids).size, ids.length, `${f}: duplicate ids`);
    body.querySelectorAll("img").forEach((img) => assert.ok(img.hasAttribute("alt"), `${f}: img without alt`));
    body.querySelectorAll(".a2ui-icon").forEach((i) => assert.equal(i.getAttribute("aria-hidden"), "true"));
    body.querySelectorAll("th").forEach((th) => assert.equal(th.getAttribute("scope"), "col"));
    body.querySelectorAll(".a2ui-badge").forEach((b) => assert.equal(b.getAttribute("role"), "status"));
  });
}

test("tabs follow the WAI-ARIA pattern: one tab stop, arrows, Home and End", () => {
  const { body } = render("fixture_sales_insight.json");
  const list = body.querySelector("[role=tablist]");
  const tabs = [...list.querySelectorAll("[role=tab]")];
  const panel = body.querySelector("[role=tabpanel]");
  assert.ok(tabs.length >= 2);
  assert.deepEqual(tabs.map((t) => t.tabIndex), [0, ...tabs.slice(1).map(() => -1)]);
  assert.equal(tabs[0].getAttribute("aria-selected"), "true");
  assert.equal(panel.getAttribute("aria-labelledby"), tabs[0].id);
  assert.equal(tabs[0].getAttribute("aria-controls"), panel.id);
  const key = (el, k) => el.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: k, bubbles: true }));
  key(tabs[0], "ArrowRight");
  assert.equal(document.activeElement, tabs[1]);
  assert.equal(tabs[1].getAttribute("aria-selected"), "true");
  assert.equal(tabs[0].tabIndex, -1);
  assert.equal(panel.getAttribute("aria-labelledby"), tabs[1].id);
  assert.ok(panel.querySelector(".a2ui-table"), "second tab's content is shown");
  key(tabs[1], "End");
  assert.equal(document.activeElement, tabs.at(-1));
  key(tabs.at(-1), "Home");
  assert.equal(document.activeElement, tabs[0]);
  key(tabs[0], "ArrowLeft");
  assert.equal(document.activeElement, tabs.at(-1), "left from the first wraps to the last");
});

test("a disabled button says why, and a field's error is tied to the field", () => {
  const { body } = render("fixture_claim_form.json");
  const submit = body.querySelector('[data-component-id="submit"] button');
  assert.equal(submit.disabled, true);
  const hint = document.getElementById(submit.getAttribute("aria-describedby"));
  assert.ok(hint.textContent.trim(), "the reason is in the description");
  assert.equal(hint.getAttribute("aria-live"), "polite");
  const required = body.querySelectorAll("input[aria-required=true], textarea[aria-required=true]");
  assert.ok(required.length > 0, "required fields are marked");
  const input = required[0];
  const err = document.getElementById(input.getAttribute("aria-describedby"));
  input.value = ""; input.dispatchEvent(new dom.window.Event("input"));
  assert.equal(input.getAttribute("aria-invalid"), "true");
  assert.ok(err.textContent.trim(), "the error text is what the field describes");
});

test("all focusable controls are reachable by keyboard (none removed from the tab order except inactive tabs)", () => {
  for (const f of fixtures) {
    const { body } = render(f);
    for (const el of body.querySelectorAll("button, input, textarea, select")) {
      if (el.getAttribute("role") === "tab" && el.getAttribute("aria-selected") === "false") continue;
      assert.notEqual(el.tabIndex, -1, `${f}: ${el.className} is out of the tab order`);
    }
  }
});

test("the open tab survives a data update (live screens don't bounce back to the first tab)", () => {
  const { r, body } = render("fixture_sales_insight.json");
  const tabs = () => [...body.querySelectorAll("[role=tab]")];
  tabs()[1].click();
  const sid = body.querySelector(".a2ui-surface").dataset.surfaceId;
  r.process([{ version: "1.0", updateDataModel: { surfaceId: sid, path: "/kpi/total", value: "₹2.00 Cr" } }]);
  assert.equal(tabs()[1].getAttribute("aria-selected"), "true");
  assert.ok(body.querySelector("[role=tabpanel] .a2ui-table"));
});
