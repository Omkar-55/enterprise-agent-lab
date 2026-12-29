// usage: node shoot.mjs <port> <out.png> '<steps json>'
import chromium from "@sparticuz/chromium";
import puppeteer from "puppeteer-core";
const [port, out, stepsJson] = process.argv.slice(2);
const steps = JSON.parse(stepsJson);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const b = await puppeteer.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true,
  defaultViewport: { width: 1280, height: 1000, deviceScaleFactor: 1.5 } });
const p = await b.newPage();
// Screenshots only: the sandbox can't reach the CDN, so serve the same Vega builds from npm.
import { readFileSync } from "node:fs";
const local = { "vega@5": "vega/build/vega.min.js", "vega-lite@5": "vega-lite/build/vega-lite.min.js", "vega-embed@6": "vega-embed/build/vega-embed.min.js" };
await p.setRequestInterception(true);
p.on("request", (r) => {
  const m = r.url().match(/^https:\/\/cdn\.jsdelivr\.net\/npm\/([^/?]+)/);
  if (m && local[m[1]]) return r.respond({ status: 200, contentType: "application/javascript", body: readFileSync(new URL("./node_modules/", import.meta.url).pathname + local[m[1]]) });
  if (!r.url().startsWith("http://127.0.0.1")) return r.abort();
  r.continue();
});
p.on("pageerror", (e) => console.error("pageerror", e.message));
await p.goto(`http://127.0.0.1:${port}/`, { waitUntil: "networkidle0", timeout: 30000 }).catch((e) => console.error(e.message));
await p.addStyleTag({ content: "html,body,main,#chat,#log{height:auto!important;max-height:none!important;overflow:visible!important}" });
await sleep(600);
let target = "surface";
let pick = -1;
for (const s of steps) {
  if (s.say) {
    await p.$eval("#prompt", (el, v) => { el.value = v; }, s.say);
    await p.$eval("#composer", (f) => f.requestSubmit());
  } else if (s.click) {
    const ok = await p.evaluate((sel, nth) => {
      const surf = [...document.querySelectorAll(".msg.surface")];
      const root = surf.at(-1) || document;
      const els = [...root.querySelectorAll(sel)];
      const el = nth === "last" ? els.at(-1) : els[nth || 0];
      if (!el) return false; el.click(); return true;
    }, s.click, s.nth);
    if (!ok) console.error("no element", s.click);
  } else if (s.tab) {
    await p.evaluate((title) => {
      const surf = [...document.querySelectorAll(".msg.surface")].at(-1);
      [...surf.querySelectorAll("button.a2ui-tab")].find((x) => x.textContent.trim() === title)?.click();
    }, s.tab);
  } else if (s.type) {
    await p.evaluate((sel, v) => {
      const el = [...document.querySelectorAll(".msg.surface")].at(-1).querySelector(sel);
      el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true }));
    }, s.type, s.value);
  } else if (s.pick) {
    pick = s.pick;
  } else if (s.page) {
    target = "page";
  } else if (s.eval) {
    await p.evaluate(s.eval);
  }
  await sleep(s.wait || 1200);
}
if (target === "page") {
  await p.screenshot({ path: out, fullPage: false });
} else {
  const el = (await p.$$(".msg.surface")).at(pick);
  if (!el) { console.error("no surface"); process.exit(1); }
  await el.screenshot({ path: out });
}
await b.close();
console.log("saved", out);
