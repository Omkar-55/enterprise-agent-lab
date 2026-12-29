// Builds a compact, accessibility-style outline of what the page RENDERS (not raw DOM source),
// so hidden text never reaches the model. Each element that can be acted on gets a stable
// reference ("ref_N") stored on the node, reused across reads until the document changes.
(args) => {
  const { filter, depth, rootRef } = args;
  const maxDepth = depth || 15;
  if (!window.__cuaRefSeq) window.__cuaRefSeq = 0;

  const INTERACTIVE = new Set(["a", "button", "input", "select", "textarea", "summary"]);
  const HEADINGS = new Set(["h1", "h2", "h3", "h4", "h5", "h6"]);

  const isVisible = (el) => {
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") return false;
    if (el.getAttribute("aria-hidden") === "true") return false;
    if (el.tagName.toLowerCase() === "input" && el.type === "hidden") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const inViewport = (el) => {
    const r = el.getBoundingClientRect();
    return r.bottom >= 0 && r.right >= 0 && r.top <= window.innerHeight && r.left <= window.innerWidth;
  };
  const roleOf = (el) => {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit;
    const tag = el.tagName.toLowerCase();
    if (tag === "a") return el.hasAttribute("href") ? "link" : "generic";
    if (tag === "button" || tag === "summary") return "button";
    if (tag === "select") return "combobox";
    if (tag === "textarea") return "textbox";
    if (tag === "input") {
      const t = (el.type || "text").toLowerCase();
      if (t === "checkbox") return "checkbox";
      if (t === "radio") return "radio";
      if (t === "submit" || t === "button" || t === "reset") return "button";
      if (t === "number") return "spinbutton";
      if (t === "file") return "file";
      return "textbox";
    }
    if (HEADINGS.has(tag)) return "heading";
    if (tag === "table") return "table";
    if (tag === "tr") return "row";
    if (tag === "td") return "cell";
    if (tag === "th") return "columnheader";
    if (tag === "form") return "form";
    if (tag === "nav") return "navigation";
    if (tag === "main") return "main";
    if (tag === "label") return "label";
    if (tag === "li") return "listitem";
    if (tag === "img") return "img";
    return null;
  };
  // typeof check: on a <form>, el.title or el.id can be a field named "title" or "id" (DOM clobbering)
  const clean = (s) => (typeof s === "string" ? s : "").replace(/\s+/g, " ").trim().slice(0, 120);
  const nameOf = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria) return clean(aria);
    const labelledby = el.getAttribute("aria-labelledby");
    if (labelledby) {
      const l = document.getElementById(labelledby);
      if (l) return clean(l.innerText);
    }
    const id = el.getAttribute("id");
    if (id) {
      const lab = document.querySelector(`label[for="${CSS.escape(id)}"]`);
      if (lab) return clean(lab.innerText);
    }
    const parentLabel = el.closest("label");
    if (parentLabel && parentLabel !== el) return clean(parentLabel.innerText);
    if (typeof el.placeholder === "string" && el.placeholder) return clean(el.placeholder);
    if (typeof el.alt === "string" && el.alt) return clean(el.alt);
    const tag = el.tagName.toLowerCase();
    if (tag === "input" && ["submit", "button"].includes(el.type)) return clean(el.value);
    if (["a", "button", "summary", "td", "th", "li", "label"].includes(tag) || HEADINGS.has(tag)) return clean(el.innerText);
    if (typeof el.title === "string" && el.title) return clean(el.title);
    return "";
  };
  const refOf = (el) => {
    let ref = el.getAttribute("data-cua-ref");
    if (!ref) {
      window.__cuaRefSeq += 1;
      ref = `ref_${window.__cuaRefSeq}`;
      el.setAttribute("data-cua-ref", ref);
    }
    return ref;
  };
  const describe = (el, role) => {
    const tag = el.tagName.toLowerCase();
    let line = `${role} "${nameOf(el)}"`;
    if (role === "heading") line += ` [level=${tag.slice(1)}]`;
    if (tag === "input" || tag === "textarea") {
      if (["checkbox", "radio"].includes(el.type)) line += el.checked ? " (checked)" : " (unchecked)";
      else if (el.type === "file") line += ` files=[${Array.from(el.files || []).map((f) => JSON.stringify(f.name)).join(", ")}]` + (el.accept ? ` accept="${clean(el.accept)}"` : "");
      else line += ` value="${clean(el.value)}"`;
      if (el.required) line += " (required)";
      if (el.readOnly) line += " (readonly)";
    }
    if (tag === "select") {
      const sel = el.options[el.selectedIndex];
      line += ` value="${sel ? clean(sel.text) : ""}"`;
      const opts = Array.from(el.options).slice(0, 25).map((o) => clean(o.text));
      line += ` options=[${opts.map((o) => JSON.stringify(o)).join(", ")}]`;
      if (el.options.length > 25) line += ` (+${el.options.length - 25} more)`;
    }
    if (el.disabled) line += " (disabled)";
    if (tag === "a" && el.getAttribute("href")) line += ` href="${clean(el.getAttribute("href"))}"`;
    return line;
  };

  const lines = [];
  const walk = (el, level) => {
    if (level > maxDepth) return;
    if (!(el instanceof Element)) return;
    const tag = el.tagName.toLowerCase();
    if (["script", "style", "noscript", "template", "meta", "link"].includes(tag)) return;
    if (!isVisible(el)) return;
    if (filter !== "all" && !inViewport(el) && el !== document.body) {
      // still descend: children may be positioned into view
    }
    const role = roleOf(el);
    const interactive = INTERACTIVE.has(tag) || ["button", "link", "checkbox", "tab", "menuitem"].includes(el.getAttribute("role") || "");
    let printed = false;
    const visibleNow = filter === "all" || inViewport(el);
    if (role && visibleNow && (filter !== "interactive" || interactive)) {
      const name = nameOf(el);
      const meaningful = interactive || ["heading", "img"].includes(role) || name;
      if (meaningful && !(role === "label" && filter === "interactive")) {
        const ref = interactive || role === "heading" || role === "row" || role === "table" || role === "form" ? ` [${refOf(el)}]` : "";
        lines.push(`${"  ".repeat(level)}${describe(el, role)}${ref}`);
        printed = true;
      }
    }
    // Plain text directly inside generic containers (paragraphs, divs, spans).
    if (!interactive && filter !== "interactive" && !["td", "th", "li", "label", "a", "button"].includes(tag) && !HEADINGS.has(tag)) {
      for (const node of el.childNodes) {
        if (node.nodeType === Node.TEXT_NODE) {
          const t = clean(node.textContent);
          if (t && visibleNow) lines.push(`${"  ".repeat(level + (printed ? 1 : 0))}text "${t}"`);
        }
      }
    }
    if (interactive && tag !== "summary") return; // controls are leaves
    if (["td", "th", "li", "label"].includes(tag) || HEADINGS.has(tag)) {
      // still surface controls nested inside cells/labels
      for (const c of el.querySelectorAll("a,button,input,select,textarea")) walk(c, level + 1);
      return;
    }
    for (const child of el.children) walk(child, level + (printed ? 1 : 0));
  };

  let root = document.body;
  if (rootRef) {
    root = document.querySelector(`[data-cua-ref="${rootRef}"]`);
    if (!root) return { error: `${rootRef} is stale or not found on the current page. Re-read the page to get fresh references.` };
  }
  walk(root, 0);
  return { lines };
}
