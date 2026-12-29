// usage: node record.mjs <port> <frames dir> '<steps json>'
// Saves a numbered PNG per moment (typed prompt, highlighted click target, result) plus a durations.json,
// for make_gif.py to turn into a GIF. Same step types as shoot.mjs, plus {"scroll": selector}.
import chromium from "@sparticuz/chromium";
import puppeteer from "puppeteer-core";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const [port, dir, stepsJson] = process.argv.slice(2);
const steps = JSON.parse(stepsJson);
mkdirSync(dir, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const b = await puppeteer.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true,
  defaultViewport: { width: 1280, height: 820, deviceScaleFactor: 1 } });
const p = await b.newPage();
const local = { "vega@5": "vega/build/vega.min.js", "vega-lite@5": "vega-lite/build/vega-lite.min.js", "vega-embed@6": "vega-embed/build/vega-embed.min.js" };
await p.setRequestInterception(true);
p.on("request", (r) => {
  const m = r.url().match(/^https:\/\/cdn\.jsdelivr\.net\/npm\/([^/?]+)/);
  if (m && local[m[1]]) return r.respond({ status: 200, contentType: "application/javascript", body: readFileSync(new URL("./node_modules/" + local[m[1]], import.meta.url)) });
  if (!r.url().startsWith("http://127.0.0.1")) return r.abort();
  r.continue();
});
await p.goto(`http://127.0.0.1:${port}/`, { waitUntil: "networkidle0", timeout: 30000 }).catch((e) => console.error(e.message));
await sleep(500);
const durations = [];
let n = 0;
const frame = async (ms) => { await p.screenshot({ path: `${dir}/f${String(n++).padStart(3, "0")}.png` }); durations.push(ms); };
const lastSurface = (sel) => `(() => { const s = [...document.querySelectorAll(".msg.surface")].at(-1) || document; return s; })()`;
await frame(900);
for (const s of steps) {
  if (s.say) {
    await p.$eval("#prompt", (el, v) => { el.value = v; }, s.say);
    await frame(1300);
    await p.$eval("#composer", (f) => f.requestSubmit());
    await sleep(s.wait || 1500);
    await p.evaluate(() => { const l = document.querySelector("#log"); if (l) l.scrollTop = l.scrollHeight; });
    await p.evaluate((i) => [...document.querySelectorAll(".msg.surface")].at(i)?.scrollIntoView({ block: "start" }), s.surface ?? -1);
    await sleep(300);
    await frame(s.hold || 2600);
  } else if (s.click) {
    const found = await p.evaluate((sel, nth) => {
      const root = [...document.querySelectorAll(".msg.surface")].at(-1) || document;
      const els = [...root.querySelectorAll(sel)];
      const el = nth === "last" ? els.at(-1) : els[nth || 0];
      if (!el) return false;
      el.scrollIntoView({ block: "center" });
      el.style.outline = "3px solid #f59e0b"; el.style.outlineOffset = "2px";
      window.__rec = el; return true;
    }, s.click, s.nth);
    if (!found) { console.error("no element", s.click); continue; }
    await sleep(200);
    await frame(1100);
    await p.evaluate(() => { window.__rec.style.outline = ""; window.__rec.click(); });
    await sleep(s.wait || 1500);
    if (s.show) await p.evaluate((sel) => document.querySelector(sel)?.scrollIntoView({ block: "start" }), s.show);
    else await p.evaluate(() => { const r = [...document.querySelectorAll("#log .msg")].at(-1); r?.scrollIntoView({ block: "end" }); });
    await sleep(300);
    await frame(s.hold || 2400);
  } else if (s.tab) {
    await p.evaluate((title) => {
      const surf = [...document.querySelectorAll(".msg.surface")].at(-1);
      const t = [...surf.querySelectorAll("button.a2ui-tab")].find((x) => x.textContent.trim() === title);
      t?.scrollIntoView({ block: "start" }); t?.click();
    }, s.tab);
    await sleep(s.wait || 700);
    await frame(s.hold || 2200);
  } else if (s.scroll) {
    await p.evaluate((sel, i) => { const root = [...document.querySelectorAll(".msg.surface")].at(i) || document;
      (sel === "surface" ? root : root.querySelector(sel))?.scrollIntoView({ block: "start" }); }, s.scroll, s.surface ?? -1);
    await sleep(300);
    await frame(s.hold || 2200);
  } else if (s.type) {
    await p.evaluate((sel, v) => {
      const el = [...document.querySelectorAll(".msg.surface")].at(-1).querySelector(sel);
      el.scrollIntoView({ block: "center" }); el.focus();
      el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true }));
    }, s.type, s.value);
    await sleep(300);
    await frame(s.hold || 1600);
  } else if (s.eval) {
    await p.evaluate(s.eval); await sleep(s.wait || 1200); await frame(s.hold || 2200);
  }
}
writeFileSync(`${dir}/durations.json`, JSON.stringify(durations));
await b.close();
console.log("frames", n, dir);
