// Minimal A2UI v1.0 renderer (vanilla JS, no build step).
//
// It implements the parts of the protocol these demos use:
//   createSurface / updateComponents / updateDataModel / deleteSurface
//   basic catalog components, @path bindings (absolute and relative),
//   two-way input binding, @checks, the basic catalog functions,
//   List templates, outbound `action` messages, and A2UI 1.0 agent functions
//   (a function the renderer can't run locally is routed to the agent with
//   `callAgentFunction`; the binding shows its last value until the
//   `agentFunctionResponse` arrives).
// Extra catalogs: the official VegaChart catalog (rendered with vega-embed
// when it is loaded) and this repo's insights catalog (KpiTile, DataTable,
// StatusBadge).
//
// For production use one of the official renderers (React, Angular, Lit,
// Flutter, SwiftUI) from https://github.com/google/A2UI. This file exists so
// the demos run with nothing but Python and a browser.

const VERSION = "1.0";

// ---------------------------------------------------------------- utilities
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function splitPointer(p) {
  if (!p || p === "/") return [];
  return p.replace(/^\//, "").split("/").map((s) => s.replace(/~1/g, "/").replace(/~0/g, "~"));
}

export function getPath(obj, pointer) {
  let cur = obj;
  for (const key of splitPointer(pointer)) {
    if (cur == null) return undefined;
    cur = cur[Array.isArray(cur) ? Number(key) : key];
  }
  return cur;
}

export function setPath(obj, pointer, value) {
  const keys = splitPointer(pointer);
  if (keys.length === 0) return isObj(value) ? value : obj;
  let cur = obj;
  keys.slice(0, -1).forEach((k, i) => {
    if (!isObj(cur[k]) && !Array.isArray(cur[k])) cur[k] = /^\d+$/.test(keys[i + 1]) ? [] : {};
    cur = cur[k];
  });
  const last = keys[keys.length - 1];
  if (value === null) delete cur[last];
  else cur[last] = value;
  return obj;
}

function joinPath(base, rel) {
  if (rel.startsWith("/")) return rel;
  return `${base.replace(/\/$/, "")}/${rel}`;
}

// ---------------------------------------------------------------- functions
const LOCALE = (typeof navigator !== "undefined" && navigator.language) || "en-IN";

function isEmpty(v) {
  return v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0);
}

const FUNCTIONS = {
  required: ({ value }) => !isEmpty(value),
  regex: ({ value, pattern }) => !isEmpty(value) && new RegExp(pattern, "u").test(String(value)),
  length: ({ value, min, max }) => {
    const n = (value ?? "").length ?? 0;
    return (min === undefined || n >= min) && (max === undefined || n <= max);
  },
  numeric: ({ value, min, max }) => {
    if (isEmpty(value)) return false;
    const n = Number(value);
    return !Number.isNaN(n) && (min === undefined || n >= min) && (max === undefined || n <= max);
  },
  email: ({ value }) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value ?? "")),
  formatNumber: ({ value, decimals, grouping = true }) =>
    Number(value ?? 0).toLocaleString(LOCALE, { minimumFractionDigits: decimals, maximumFractionDigits: decimals ?? 2, useGrouping: grouping }),
  formatCurrency: ({ value, currency, decimals, grouping = true }) =>
    Number(value ?? 0).toLocaleString(LOCALE, { style: "currency", currency, minimumFractionDigits: decimals, maximumFractionDigits: decimals ?? 0, useGrouping: grouping }),
  formatDate: ({ value }) => {
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? String(value ?? "") : d.toLocaleDateString(LOCALE, { day: "2-digit", month: "short", year: "numeric" });
  },
  pluralize: ({ value, zero, one, other }) => (Number(value) === 0 && zero !== undefined ? zero : Number(value) === 1 ? one ?? other : other),
  and: ({ values }) => values.every(Boolean),
  or: ({ values }) => values.some(Boolean),
  not: ({ value }) => !value,
};

// ---------------------------------------------------------------- renderer
export class A2uiRenderer {
  /**
   * @param {object} opts
   * @param {(surfaceId: string) => HTMLElement} opts.mount  where to put a new surface
   * @param {(actionMessage: object, dataModel: object) => void} opts.onAction
   * @param {(callAgentFunctionMessage: object) => void} [opts.onFunctionCall]  send it to the agent;
   *        feed the agentFunctionResponse back through process()
   */
  constructor({ mount, onAction, onFunctionCall, document: doc }) {
    this.mount = mount;
    this.onAction = onAction;
    this.onFunctionCall = onFunctionCall;
    this.pendingCalls = new Map(); // functionCallId -> { s, key, slot }
    this.callSeq = 0;
    this.doc = doc || globalThis.document;
    this.surfaces = new Map();
  }

  process(messages) {
    for (const msg of [].concat(messages)) this.processOne(msg);
  }

  processOne(msg) {
    if (msg.version !== VERSION) console.warn("A2UI version", msg.version, "not 1.0");
    if (msg.createSurface) {
      const b = msg.createSurface;
      if (this.surfaces.has(b.surfaceId)) throw new Error(`surface ${b.surfaceId} already exists`);
      const el = this.mount(b.surfaceId);
      el.classList.add("a2ui-surface");
      el.dataset.surfaceId = b.surfaceId;
      el.setAttribute("role", "region");
      el.setAttribute("aria-label", b.surfaceId.replace(/[-_]\d+$/, "").replace(/[-_]/g, " "));
      const s = { id: b.surfaceId, el, catalogId: b.catalogId, sendDataModel: !!b.sendDataModel, components: new Map(), data: structuredClone(b.dataModel || {}), refreshers: [],
        fnCache: new Map(), fnLast: new Map(), fnBusy: new Set(), fnQueued: new Map(), openTabs: new Map() };
      this.surfaces.set(b.surfaceId, s);
      (b.components || []).forEach((c) => s.components.set(c.id, c));
      this.render(s);
    } else if (msg.updateComponents) {
      const s = this.need(msg.updateComponents.surfaceId);
      msg.updateComponents.components.forEach((c) => s.components.set(c.id, c));
      this.render(s);
    } else if (msg.updateDataModel) {
      const b = msg.updateDataModel;
      const s = this.need(b.surfaceId);
      const p = b.path || "/";
      if (p === "/") s.data = structuredClone(b.value ?? {});
      else setPath(s.data, p, structuredClone(b.value));
      this.render(s);
    } else if (msg.agentFunctionResponse) {
      const r = msg.agentFunctionResponse;
      const p = this.pendingCalls.get(r.functionCallId);
      if (!p) return;
      this.pendingCalls.delete(r.functionCallId);
      const { s, key, slot } = p;
      const ok = !("error" in r);
      s.fnCache.set(key, { ok, value: ok ? r.value : null });
      if (ok) s.fnLast.set(slot, r.value);
      s.fnBusy.delete(slot);
      const next = s.fnQueued.get(slot);
      s.fnQueued.delete(slot);
      if (next && !s.fnCache.has(next.key)) this.dispatchAgentCall(s, next);
      if (this.surfaces.has(s.id)) this.refresh(s);
    } else if (msg.deleteSurface) {
      const s = this.surfaces.get(msg.deleteSurface.surfaceId);
      if (s) { s.el.remove(); this.surfaces.delete(s.id); }
    }
  }

  need(id) {
    const s = this.surfaces.get(id);
    if (!s) throw new Error(`unknown surface ${id}`);
    return s;
  }

  // ------------------------------------------------------------ resolution
  resolve(s, value, base = "") {
    if (Array.isArray(value)) return value.map((v) => this.resolve(s, v, base));
    if (!isObj(value)) return value;
    if ("@path" in value) return getPath(s.data, joinPath(base, value["@path"]));
    if ("@call" in value) return this.call(s, value["@call"], value.args || {}, base, value.catalogId);
    return value; // literal object (e.g. a Vega spec)
  }

  call(s, name, args, base, catalogId) {
    const resolved = {};
    for (const [k, v] of Object.entries(args)) resolved[k] = name === "formatString" && k === "value" ? v : this.resolve(s, v, base);
    if (name === "formatString") {
      return String(this.resolve(s, args.value, base) ?? "").replace(/\$\{([^}]+)\}/g, (_, expr) => {
        const v = getPath(s.data, joinPath(base, expr.trim()));
        return v === undefined || v === null ? "" : String(v);
      });
    }
    const fn = FUNCTIONS[name];
    if (fn && (!catalogId || catalogId === s.catalogId || catalogId.includes("/catalogs/basic/"))) return fn(resolved);
    return this.agentCall(s, name, catalogId || s.catalogId, resolved);
  }

  // A2UI 1.0: no local implementation -> route to the agent. At most one call
  // per function and surface is in flight; newer arguments wait in a queue of
  // one, so dragging a slider sends a handful of calls, not hundreds.
  agentCall(s, name, catalogId, args) {
    const key = JSON.stringify([catalogId, name, args]);
    const slot = `${catalogId}#${name}`;
    const hit = s.fnCache.get(key);
    if (hit) return hit.value;
    if (!this.onFunctionCall) return undefined;
    const call = { key, slot, name, catalogId, args };
    if (s.fnBusy.has(slot)) s.fnQueued.set(slot, call);
    else this.dispatchAgentCall(s, call);
    return s.fnLast.get(slot); // keep showing the previous answer while waiting
  }

  dispatchAgentCall(s, { key, slot, name, catalogId, args }) {
    const functionCallId = `fc-${++this.callSeq}`;
    s.fnBusy.add(slot);
    this.pendingCalls.set(functionCallId, { s, key, slot });
    this.onFunctionCall({
      version: VERSION,
      callAgentFunction: { surfaceId: s.id, functionCallId, callFunction: { "@call": name, catalogId, args } },
    });
  }

  runChecks(s, comp, base) {
    for (const rule of comp["@checks"] || []) {
      const r = this.resolve(s, rule.condition, base);
      if (r === undefined && isObj(rule.condition) && "@call" in rule.condition) return "Checking…";
      const ok = isObj(r) ? r.valid !== false : !!r;
      if (!ok) return rule.message || (isObj(r) && r.message) || "Invalid value";
    }
    return null;
  }

  // ------------------------------------------------------------- rendering
  render(s) {
    s.refreshers = [];
    const active = this.doc.activeElement;
    const focusKey = active && s.el.contains(active) ? active.dataset.key : null;
    s.el.replaceChildren(this.node(s, "root", "", new Set()));
    if (focusKey) {
      const sel = globalThis.CSS?.escape ? CSS.escape(focusKey) : focusKey.replace(/"/g, '\\"');
      s.el.querySelector(`[data-key="${sel}"]`)?.focus();
    }
    this.refresh(s);
  }

  refresh(s) {
    for (const r of s.refreshers) r();
  }

  node(s, id, base, seen) {
    const comp = s.components.get(id);
    const doc = this.doc;
    if (!comp) {
      const ph = doc.createElement("div");
      ph.className = "a2ui-missing";
      ph.textContent = `…`; // child not streamed yet
      return ph;
    }
    if (seen.has(`${id}@${base}`)) throw new Error(`cycle at ${id}`);
    const nextSeen = new Set(seen).add(`${id}@${base}`);
    const el = this.build(s, comp, base, nextSeen);
    el.dataset.componentId = id;
    if (comp.weight !== undefined) el.style.flex = String(comp.weight);
    return el;
  }

  children(s, spec, base, seen) {
    if (Array.isArray(spec)) return spec.map((cid) => this.node(s, cid, base, seen));
    if (isObj(spec)) {
      const listPath = joinPath(base, spec.path);
      const items = getPath(s.data, listPath) || [];
      return items.map((_, i) => this.node(s, spec.componentId, `${listPath}/${i}`, seen));
    }
    return [];
  }

  bindText(s, el, value, base, html = false) {
    const set = () => {
      const v = this.resolve(s, value, base);
      if (html) el.innerHTML = markdown(v); else el.textContent = v ?? "";
    };
    set();
    if (isObj(value)) s.refreshers.push(set);
  }

  build(s, c, base, seen) {
    const doc = this.doc;
    const mk = (tag, cls) => { const e = doc.createElement(tag); if (cls) e.className = cls; return e; };
    const key = `${c.id}@${base}`;
    switch (c.component) {
      case "Text": {
        const e = mk("div", `a2ui-text ${c.variant === "caption" ? "a2ui-caption" : ""}`);
        this.bindText(s, e, c.text, base, true);
        return e;
      }
      case "Image": {
        const e = mk("img", "a2ui-image");
        const url = String(this.resolve(s, c.url, base) || "");
        if (/^(https:|data:image\/)/.test(url)) e.src = url;
        e.alt = this.resolve(s, c.description, base) || "";
        return e;
      }
      case "Icon": {
        const e = mk("span", "a2ui-icon");
        e.setAttribute("aria-hidden", "true");
        e.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20"><path d="${esc(this.resolve(s, c.svgPath, base))}"/></svg>`;
        return e;
      }
      case "Row":
      case "Column":
      case "List": {
        const horizontal = c.component === "Row" || (c.component === "List" && c.direction === "horizontal");
        const e = mk("div", `a2ui-${c.component.toLowerCase()} ${horizontal ? "a2ui-h" : "a2ui-v"}`);
        if (c.justify) e.style.justifyContent = flexValue(c.justify);
        if (c.align) e.style.alignItems = flexValue(c.align);
        e.append(...this.children(s, c.children, base, seen));
        return e;
      }
      case "Card": {
        const e = mk("div", "a2ui-card");
        e.append(this.node(s, c.child, base, seen));
        return e;
      }
      case "Divider":
        return mk(c.axis === "vertical" ? "span" : "hr", "a2ui-divider");
      case "Tabs": {
        // WAI-ARIA tabs: one tab stop, arrow keys / Home / End move between tabs, the panel is labelled by its tab.
        const e = mk("div", "a2ui-tabs");
        const bar = mk("div", "a2ui-tabbar");
        bar.setAttribute("role", "tablist");
        const body = mk("div", "a2ui-tabbody");
        const uid = `${s.id}-${c.id}-${base}`.replace(/[^\w-]/g, "_");
        body.id = `${uid}-panel`;
        body.setAttribute("role", "tabpanel");
        body.tabIndex = 0;
        const tabs = [];
        const select = (i, focus) => {
          s.openTabs?.set(uid, i); // survives re-renders, so a data update doesn't bounce you back to the first tab
          tabs.forEach((x, j) => { const on = j === i; x.classList.toggle("on", on); x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1; });
          body.setAttribute("aria-labelledby", tabs[i].id);
          body.replaceChildren(this.node(s, c.tabs[i].child, base, seen));
          if (focus) tabs[i].focus();
        };
        c.tabs.forEach((t, i) => {
          const b = mk("button", "a2ui-tab");
          b.type = "button";
          b.id = `${uid}-tab-${i}`;
          b.dataset.key = b.id;
          b.setAttribute("role", "tab");
          b.setAttribute("aria-controls", body.id);
          this.bindText(s, b, t.title, base);
          b.onclick = () => select(i, false);
          b.addEventListener("keydown", (ev) => {
            const n = tabs.length;
            const to = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[ev.key];
            if (to === undefined) return;
            ev.preventDefault();
            select(to, true);
          });
          tabs.push(b);
          bar.append(b);
        });
        if (tabs.length) select(Math.min(s.openTabs?.get(uid) ?? 0, tabs.length - 1), false);
        e.append(bar, body);
        return e;
      }
      case "Modal": {
        const e = mk("div", "a2ui-modal-host");
        const trigger = this.node(s, c.trigger, base, seen);
        const dlg = mk("dialog", "a2ui-modal");
        dlg.append(this.node(s, c.content, base, seen));
        dlg.setAttribute("aria-modal", "true");
        const title = dlg.querySelector("h1, h2, h3, .a2ui-text");
        if (title) dlg.setAttribute("aria-label", title.textContent.trim().slice(0, 80));
        const close = mk("button", "a2ui-modal-close"); close.type = "button"; close.textContent = "Close"; close.onclick = () => dlg.close();
        dlg.append(close);
        dlg.addEventListener("close", () => (trigger.querySelector("button") || trigger).focus?.());
        trigger.addEventListener("click", () => dlg.showModal?.());
        e.append(trigger, dlg);
        return e;
      }
      case "Button": {
        const e = mk("button", `a2ui-button ${c.variant || "default"}`);
        e.type = "button";
        e.append(this.node(s, c.child, base, seen));
        const hint = mk("div", "a2ui-hint");
        hint.id = `${s.id}-${key}-hint`.replace(/[^\w-]/g, "_");
        hint.setAttribute("aria-live", "polite");
        const wrap = mk("div", "a2ui-button-wrap");
        wrap.append(e, hint);
        s.refreshers.push(() => {
          const err = this.runChecks(s, c, base);
          e.disabled = !!err;
          hint.textContent = err || "";
          if (err) e.setAttribute("aria-describedby", hint.id); else e.removeAttribute("aria-describedby");
        });
        e.onclick = () => this.fire(s, c, base);
        return wrap;
      }
      case "TextField":
      case "DateTimeInput":
      case "Slider": {
        const field = mk("label", "a2ui-field");
        const label = mk("span", "a2ui-label");
        this.bindText(s, label, c.label, base);
        let input;
        if (c.component === "TextField" && c.variant === "longText") input = mk("textarea");
        else {
          input = mk("input");
          input.type = c.component === "Slider" ? "range"
            : c.component === "DateTimeInput" ? (c.enableDate && c.enableTime ? "datetime-local" : c.enableTime ? "time" : "date")
            : c.variant === "number" ? "number" : c.variant === "obscured" ? "password" : "text";
          if (c.min !== undefined) input.min = this.resolve(s, c.min, base);
          if (c.max !== undefined) input.max = this.resolve(s, c.max, base);
          if (c.steps) input.step = String((Number(c.max) - Number(c.min || 0)) / c.steps);
        }
        input.dataset.key = key;
        if (c.placeholder) input.placeholder = this.resolve(s, c.placeholder, base) ?? "";
        const target = isObj(c.value) && c.value["@path"] ? joinPath(base, c.value["@path"]) : null;
        const err = mk("span", "a2ui-error");
        err.id = `${s.id}-${key}-err`.replace(/[^\w-]/g, "_");
        err.setAttribute("aria-live", "polite");
        input.setAttribute("aria-describedby", err.id);
        if ((c["@checks"] || []).some((k) => k?.condition?.["@call"] === "required")) input.setAttribute("aria-required", "true");
        const sync = () => {
          const v = this.resolve(s, c.value, base);
          if (this.doc.activeElement !== input) input.value = v ?? "";
          const msg = this.runChecks(s, c, base);
          err.textContent = input.dataset.touched ? msg || "" : "";
          input.setAttribute("aria-invalid", msg && input.dataset.touched ? "true" : "false");
        };
        input.addEventListener("input", () => {
          input.dataset.touched = "1";
          if (target) {
            const raw = input.value;
            const v = input.type === "number" || input.type === "range" ? (raw === "" ? "" : Number(raw)) : raw;
            setPath(s.data, target, v);
          }
          this.refresh(s);
        });
        s.refreshers.push(sync);
        field.append(label, input, err);
        return field;
      }
      case "CheckBox": {
        const field = mk("label", "a2ui-check");
        const input = mk("input");
        input.type = "checkbox";
        input.dataset.key = key;
        const span = mk("span");
        this.bindText(s, span, c.label, base);
        const target = isObj(c.value) && c.value["@path"] ? joinPath(base, c.value["@path"]) : null;
        const err = mk("span", "a2ui-error");
        err.id = `${s.id}-${key}-err`.replace(/[^\w-]/g, "_");
        err.setAttribute("aria-live", "polite");
        input.setAttribute("aria-describedby", err.id);
        s.refreshers.push(() => {
          input.checked = !!this.resolve(s, c.value, base);
          err.textContent = input.dataset.touched ? this.runChecks(s, c, base) || "" : "";
        });
        input.addEventListener("change", () => { input.dataset.touched = "1"; if (target) setPath(s.data, target, input.checked); this.refresh(s); });
        field.append(input, span, err);
        return field;
      }
      case "ChoicePicker": {
        const multi = c.variant === "multipleSelection";
        const field = mk("fieldset", `a2ui-choice ${c.displayStyle === "chips" ? "chips" : ""}`);
        if (!multi) field.setAttribute("role", "radiogroup");
        const legend = mk("legend");
        this.bindText(s, legend, c.label, base);
        field.append(legend);
        const target = isObj(c.value) && c.value["@path"] ? joinPath(base, c.value["@path"]) : null;
        const err = mk("span", "a2ui-error");
        const inputs = [];
        for (const opt of c.options) {
          const l = mk("label", "a2ui-option");
          const i = mk("input");
          i.type = multi ? "checkbox" : "radio";
          i.name = key;
          i.value = opt.value;
          const t = mk("span");
          this.bindText(s, t, opt.label, base);
          i.addEventListener("change", () => {
            field.dataset.touched = "1";
            const current = [].concat(this.resolve(s, c.value, base) || []);
            const next = multi ? (i.checked ? [...new Set([...current, opt.value])] : current.filter((v) => v !== opt.value)) : [opt.value];
            if (target) setPath(s.data, target, next);
            this.refresh(s);
          });
          inputs.push(i);
          l.append(i, t);
          field.append(l);
        }
        s.refreshers.push(() => {
          const sel = [].concat(this.resolve(s, c.value, base) || []);
          inputs.forEach((i) => { i.checked = sel.includes(i.value); i.parentElement.classList.toggle("on", i.checked); });
          err.textContent = field.dataset.touched ? this.runChecks(s, c, base) || "" : "";
        });
        field.append(err);
        return field;
      }
      // ------------------------------------------------ VegaChart catalog
      case "VegaChart": {
        const e = mk("div", "a2ui-chart");
        const spec = structuredClone(this.resolve(s, c.spec, base) || {});
        const named = typeof spec.title === "string" ? spec.title : spec.title?.text || spec.description;
        e.setAttribute("role", "img");
        e.setAttribute("aria-label", named ? `Chart: ${named}` : "Chart");
        const height = this.resolve(s, c.height, base) || 290;
        spec.height = spec.height || height - 40;
        spec.width = spec.width || "container";
        e.style.minHeight = `${height}px`;
        const embed = globalThis.vegaEmbed;
        if (embed) {
          embed(e, spec, { actions: false, renderer: "svg" }).catch((err) => { e.textContent = `Chart error: ${err.message}`; });
        } else {
          e.classList.add("a2ui-chart-fallback");
          e.textContent = "Chart library not loaded (vega-embed is fetched from a CDN). The data is in the table.";
        }
        return e;
      }
      // ------------------------------------------------ insights catalog
      case "KpiTile": {
        const e = mk("div", `a2ui-kpi ${c.trend || ""}`);
        const l = mk("div", "kpi-label"); this.bindText(s, l, c.label, base);
        e.setAttribute("role", "group");
        l.id = `${s.id}-${key}-label`.replace(/[^\w-]/g, "_");
        e.setAttribute("aria-labelledby", l.id);
        const v = mk("div", "kpi-value"); this.bindText(s, v, c.value, base);
        e.append(l, v);
        if (c.delta !== undefined) {
          const d = mk("div", "kpi-delta");
          const arrow = c.trend === "up" ? "▲ " : c.trend === "down" ? "▼ " : "";
          const set = () => { d.textContent = arrow + (this.resolve(s, c.delta, base) ?? ""); };
          set(); s.refreshers.push(set);
          e.append(d);
        }
        return e;
      }
      case "DataTable": {
        const wrap = mk("div", "a2ui-table-wrap");
        const table = mk("table", "a2ui-table");
        const head = mk("thead");
        head.innerHTML = `<tr>${c.columns.map((col) => `<th scope="col" class="${col.format && col.format !== "text" ? "num" : ""}">${esc(col.label)}</th>`).join("")}</tr>`;
        const body = mk("tbody");
        const rows = [].concat(this.resolve(s, c.rows, base) || []);
        body.innerHTML = rows.map((r) => `<tr>${c.columns.map((col) => `<td class="${col.format && col.format !== "text" ? "num" : ""}">${esc(fmtCell(r[col.key], col.format, c.currency || "INR"))}</td>`).join("")}</tr>`).join("");
        table.append(head, body);
        wrap.append(table);
        return wrap;
      }
      case "StatusBadge": {
        const e = mk("span", `a2ui-badge ${c.tone || "neutral"}`);
        e.setAttribute("role", "status");
        this.bindText(s, e, c.label, base);
        return e;
      }
      default: {
        const e = mk("div", "a2ui-unknown");
        e.textContent = `Unsupported component: ${c.component}`;
        return e;
      }
    }
  }

  fire(s, c, base) {
    if (this.runChecks(s, c, base)) return;
    const ev = c.action?.event;
    if (!ev) return; // functionCall actions run locally; none are used here
    const context = {};
    for (const [k, v] of Object.entries(ev.context || {})) context[k] = this.resolve(s, v, base);
    const action = {
      version: VERSION,
      action: {
        name: ev.name,
        surfaceId: s.id,
        sourceComponentId: c.id,
        timestamp: new Date().toISOString(),
        context,
      },
    };
    if (ev.userMessage !== undefined) action.action.userMessage = this.resolve(s, ev.userMessage, base);
    this.onAction(action, s.sendDataModel ? structuredClone(s.data) : undefined);
  }
}

function flexValue(v) {
  return { start: "flex-start", end: "flex-end", spaceBetween: "space-between", spaceAround: "space-around", spaceEvenly: "space-evenly" }[v] || v;
}

function fmtCell(v, format, currency) {
  if (v === undefined || v === null) return "";
  if (format === "currency") return Number(v).toLocaleString(LOCALE, { style: "currency", currency, maximumFractionDigits: 0 });
  if (format === "number") return Number(v).toLocaleString(LOCALE, { maximumFractionDigits: 1 });
  if (format === "percent") return `${Number(v).toLocaleString(LOCALE, { maximumFractionDigits: 1 })}%`;
  return String(v);
}

// Simple Markdown: headings, bold, italics, bullet lists. Input is escaped first.
export function markdown(src) {
  const lines = esc(src ?? "").split("\n");
  const out = [];
  let list = false;
  for (const line of lines) {
    const inline = line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/(^|\s)\*(.+?)\*/g, "$1<em>$2</em>").replace(/`(.+?)`/g, "<code>$1</code>");
    const h = /^(#{1,4})\s+(.*)$/.exec(inline);
    const li = /^\s*[-•]\s+(.*)$/.exec(inline);
    if (li) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${li[1]}</li>`); continue; }
    if (list) { out.push("</ul>"); list = false; }
    if (h) out.push(`<h${h[1].length + 1}>${h[2]}</h${h[1].length + 1}>`);
    else if (inline.trim()) out.push(`<p>${inline}</p>`);
  }
  if (list) out.push("</ul>");
  return out.join("");
}
