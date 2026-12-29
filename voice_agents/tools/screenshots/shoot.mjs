// usage: node shoot.mjs <url> <out.png> '<steps json>'
// Steps: {"click": css} {"say": text} {"select": [css, value]} {"eval": js} {"wait": ms}
// Speech output is stubbed (headless Chrome has no voices) and turns are typed into the page.
import chromium from "@sparticuz/chromium";
import puppeteer from "puppeteer-core";

const [url, out, stepsJson] = process.argv.slice(2);
const steps = JSON.parse(stepsJson || "[]");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const b = await puppeteer.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true,
  defaultViewport: { width: 1360, height: 900, deviceScaleFactor: 1.5 } });
const p = await b.newPage();
await p.evaluateOnNewDocument(() => {
  const fake = { speaking: false, getVoices: () => [], cancel() {}, speak(u) { setTimeout(() => u.onend && u.onend(), 20); } };
  Object.defineProperty(window, "speechSynthesis", { value: fake, configurable: true });
  if (!window.SpeechSynthesisUtterance) window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
});
p.on("pageerror", (e) => console.error("pageerror", e.message));
await p.goto(url, { waitUntil: "networkidle0", timeout: 30000 });
await p.addStyleTag({ content: ".notice{display:none!important}" });
await sleep(500);
const count = () => p.evaluate(() => document.querySelectorAll("#transcript .msg").length);
for (const s of steps) {
  if (s.click) {
    await p.evaluate((sel) => document.querySelector(sel)?.click(), s.click);
  } else if (s.select) {
    await p.select(s.select[0], s.select[1]);
  } else if (s.say) {
    const before = await count();
    await p.$eval("#typed", (el, v) => { el.value = v; }, s.say);
    await p.evaluate(() => document.querySelector("#sendBtn").click());
    for (let i = 0; i < 40 && (await count()) < before + 2; i++) await sleep(100);
  } else if (s.eval) {
    await p.evaluate(s.eval);
  }
  await sleep(s.wait || 400);
}
await p.evaluate(() => document.querySelectorAll("#transcript, #trace").forEach((el) => { el.scrollTop = el.scrollHeight; }));
await sleep(300);
await p.screenshot({ path: out, fullPage: !!process.env.FULL_PAGE });
await b.close();
console.log("wrote", out);
