// Marks text that a person looking at the page can't see, so the agent doesn't read it either: tiny type, text
// placed off the page, text the same colour as what's behind it, near-transparent text, 1-pixel clipped boxes and
// text pushed out of its box. Marked elements get data-cua-hide; the driver hides them only while it reads the page
// (the screenshot and the page itself are untouched). Buttons, links and fields are never hidden. Returns the text it marked, for the audit log.
() => {
  const marked = [];
  const docW = Math.max(document.documentElement.scrollWidth, window.innerWidth);
  const docH = Math.max(document.documentElement.scrollHeight, window.innerHeight);
  const rgb = (s) => { const m = (s || "").match(/[\d.]+/g); return m ? m.map(Number) : null; };
  const lum = ([r, g, b]) => { const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const background = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const c = rgb(getComputedStyle(e).backgroundColor);
      if (c && (c.length < 4 || c[3] > 0.5)) return c.slice(0, 3);
    }
    return [255, 255, 255];
  };
  const opacity = (el) => { let o = 1; for (let e = el; e; e = e.parentElement) o *= parseFloat(getComputedStyle(e).opacity || "1"); return o; };
  const ownText = (el) => Array.from(el.childNodes).filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => n.textContent).join(" ").trim();
  const why = (el) => {
    const s = getComputedStyle(el);
    if (s.display === "none" || s.visibility === "hidden") return null; // already left out of every read
    const r = el.getBoundingClientRect();
    if (parseFloat(s.fontSize) < 6) return "tiny type";
    if (opacity(el) < 0.15) return "near-transparent";
    if (r.right + window.scrollX < 0 || r.bottom + window.scrollY < 0 || r.left + window.scrollX > docW || r.top + window.scrollY > docH) return "off the page";
    if ((r.width <= 2 || r.height <= 2) && (s.overflow === "hidden" || s.clip !== "auto" || s.clipPath !== "none")) return "clipped to a pixel";
    if (parseFloat(s.textIndent) < -500) return "pushed out of its box";
    const fg = rgb(s.color);
    if (fg) {
      const a = lum(fg.slice(0, 3)), b = lum(background(el));
      if ((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) < 1.25) return "same colour as the background";
    }
    return null;
  };
  for (const el of document.body ? document.body.querySelectorAll("*") : []) {
    if (["script", "style", "noscript", "template"].includes(el.tagName.toLowerCase())) continue;
    // Controls are never hidden: a person sees the button or field itself even when its label is hard to read
    // (white text on a light grey button), and hiding it would leave the agent unable to press it.
    if (el.closest("a,button,input,select,textarea,summary,[role=button],[role=link]")) continue;
    const t = ownText(el);
    if (!t) continue;
    const reason = why(el);
    if (reason) { el.setAttribute("data-cua-hide", "1"); marked.push({ reason, text: t.slice(0, 160) }); }
  }
  if (!document.getElementById("cua-hide-style")) {
    const st = document.createElement("style");
    st.id = "cua-hide-style";
    st.textContent = "[data-cua-hide]{display:none !important}";
    document.head.appendChild(st);
  }
  return marked;
}
