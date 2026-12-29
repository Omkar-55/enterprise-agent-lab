"""Marketplace sync agent: keep price, stock and status on two marketplace seller portals in step with the ERP export.

Examples (run from computer_use_agents/):
    python -m marketplace_sync_agent.run                    # scripted; you approve big price moves and delistings
    python -m marketplace_sync_agent.run --approval deny    # routine changes only; nothing that needs approval
    python -m marketplace_sync_agent.run --planner deepseek --headed
    python -m marketplace_sync_agent.run --erp my_export.csv
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import act_scripted, act_with_model, read_scripted, read_with_model
from .apps.portals import LOGINS, PASSWORD, create_bazaarly, create_kartio
from .sync import Change, Listing, as_dicts, load_erp, matches, money, plan

HERE = Path(__file__).parent
SAVE = {"bazaarly": re.compile(r"^/inventory/([^/]+)$"), "kartio": re.compile(r"^/products/([^/]+)$")}
NAMES = {"bazaarly": "Bazaarly", "kartio": "Kartio"}


def _terminal_ask(q: str) -> bool:
    try:
        return input(q).strip().lower() in ("y", "yes")
    except EOFError:
        return False


class ChangeGate:
    """A save runs only if it is a planned update whose form sends exactly the planned values. Big price moves and taking
    a product off sale also need a person's yes. Nothing is saved during the read phase."""

    def __init__(self, urls: dict[str, str], *, mode: str, audit: AuditLog, ask: Callable[[str], bool] | None = None):
        self.portal_of = {u: p for p, u in urls.items()}
        self.mode, self.audit, self.ask = mode, audit, ask or _terminal_ask
        self.changes: list[Change] = []
        self.browser = None
        self.reading = True
        self.landed: Callable[[Change], bool] | None = None  # set by main: does the portal already show this change?
        self.refused: list[str] = []
        self.decisions: list[dict] = []

    def __call__(self, context: BetaConfirmContext) -> bool:
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the Save buttons)")
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        form = self.browser.form_of(context.input.target)
        if form.get("method") != "post" or not form.get("is_submit"):
            return True
        parts = urlsplit(context.tab_url or "")
        portal = self.portal_of.get(f"{parts.scheme}://{parts.netloc}")
        m = SAVE[portal].match(urlsplit(form.get("action", "")).path) if portal else None
        if self.reading or not m:
            return self._refuse(f"save {form.get('action')} " + ("during the read phase" if self.reading else "(not a listing save)"))
        sku, f = m.group(1), form.get("fields", {})
        c = next((c for c in self.changes if (c.portal, c.sku) == (portal, sku) and c.decision == "update" and (
            c.outcome in ("pending", "retry") or (c.outcome == "submitted" and self.landed and not self.landed(c)))), None)
        if c is not None and c.outcome == "submitted":
            c.outcome = "retry"  # approved, but the press never landed (a notice over the page, an expired session)
        if c is None:
            return self._refuse(f"{NAMES[portal]} {sku}: not a planned change")
        sent = {"price": f.get("price"), "stock": f.get("stock") if portal == "bazaarly" else f.get("qty")}
        if portal == "kartio":
            sent["status"] = f.get("status")
        if not matches(portal, sent, c.target):
            diff = ", ".join(f"{k} {sent.get(k)!r} (planned {v!r})" for k, v in c.target.items() if not matches(portal, {k: sent.get(k)}, {k: v}))
            return self._refuse(f"{NAMES[portal]} {sku}: the form would send {diff}")
        if c.outcome == "retry":
            ok, who = True, "earlier approval (redone: the first press didn't land)"
        elif c.needs_approval:
            ok, who = self._approve(c)
        else:
            ok, who = True, "policy (routine change within limits)"
        self.decisions.append({"portal": portal, "sku": sku, "decision": "approved" if ok else "declined", "approver": who})
        self.audit.approval(context.member, f"{NAMES[portal]} {sku}: {c.why}", "approved" if ok else "declined", who)
        c.outcome = "submitted" if ok else "declined"
        return ok

    def _approve(self, c: Change) -> tuple[bool, str]:
        if self.mode != "ask":
            return self.mode == "approve", f"auto (--approval {self.mode})"
        rows = [f"  {k:<8} {c.before.get(k, '-'):<10} -> {v}" for k, v in c.target.items()]
        packet = "\n".join(["=" * 72, f"APPROVAL NEEDED: {NAMES[c.portal]} {c.sku} ({c.why})", "-" * 72, *rows, ""])
        return self.ask(packet + "Save? [y/N] "), "human (terminal)"

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (change gate)")
        return False


def _login(portal: str, base: str):
    return httpx.post(f"{base}/login", data={"username": LOGINS[portal][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def live_listings(urls: dict[str, str], cookies: dict) -> dict[tuple[str, str], dict]:
    """What each portal shows now, read by the harness (for grounding the agent's readings and for the final check)."""
    out = {}
    page = 1
    while True:
        raw = httpx.get(f"{urls['bazaarly']}/inventory?page={page}", cookies=cookies["bazaarly"], timeout=30).text
        for sku, price, stock in re.findall(r"aria-label='Price for ([^']+)' value='([^']*)'>.*?aria-label='Stock for \1' value='([^']*)'", raw):
            title = re.search(rf"<td>{re.escape(sku)}</td><td>([^<]*)</td>", raw)
            out[("bazaarly", sku)] = {"title": unescape(title.group(1)) if title else "", "price": price, "stock": stock}
        if f"?page={page + 1}'" not in raw:
            break
        page += 1
    raw = httpx.get(f"{urls['kartio']}/products", cookies=cookies["kartio"], timeout=30).text
    for sku, title, price, qty, status in re.findall(r"<tr><td>([^<]+)</td><td>([^<]*)</td><td>₹([\d,]+)</td><td>(\d+)</td><td>(\w+)</td>", raw):
        out[("kartio", sku)] = {"title": unescape(title), "price": price.replace(",", ""), "stock": qty, "status": status}
    return out


def ground(readings: list[Listing], live: dict) -> tuple[list[Listing], list[str]]:
    kept, notes = [], []
    for li in readings:
        v = live.get((li.portal, li.sku))
        ok = v and money(li.price) == money(v["price"]) and str(li.stock) == v["stock"] and (li.portal != "kartio" or li.status == v["status"])
        (kept.append(li) if ok else notes.append(f"{li.portal} {li.sku}: reported values are not what the page shows; left out"))
    seen = {(li.portal, li.sku) for li in kept}
    notes += [f"{p} {s}: on the portal but not read; not checked" for (p, s) in live if (p, s) not in seen]
    return kept, notes


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--erp", type=Path, default=HERE / "erp_export.csv")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    if not args.erp.exists():
        ap.error(f"no ERP export at {args.erp}: give a CSV with the same columns as {HERE.name}/erp_export.csv")
    erp = load_erp(args.erp)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"bazaarly": create_bazaarly(), "kartio": create_kartio()}
    print(f"\n[1/4] ERP export: {len(erp)} products ({args.erp.name})")

    with serve(apps["bazaarly"]) as bz, serve(apps["kartio"]) as kt:
        urls = {"bazaarly": bz, "kartio": kt}
        cookies = {p: _login(p, u) for p, u in urls.items()}

        def renewer(p: str, u: str):
            def renew() -> dict:  # sign in again when a page says the session expired; the model never holds the password
                cookies[p] = _login(p, u)
                return {"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u}
            return renew

        gate = ChangeGate(urls, mode=args.approval, audit=audit, ask=ask)
        bc = [{"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u} for p, u in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               relogin={u: renewer(p, u) for p, u in urls.items()}) as browser:
            gate.browser = browser
            print(f"\n[2/4] Reading both seller portals with the {args.planner} planner")
            readings = read_scripted(browser, urls) if args.planner == "scripted" else read_with_model(browser, urls, planner=args.planner, model=args.model)
            before = live_listings(urls, cookies)
            readings, notes = ground(readings, before)
            changes, plan_notes = plan(readings, erp)
            notes += plan_notes
            gate.changes = changes
            gate.landed = lambda c: matches(c.portal, live_listings(urls, cookies).get((c.portal, c.sku), {}), c.target)
            for c in changes:
                print(f"  {NAMES[c.portal]:<8} {c.sku:<11} {c.decision:<8}{' (approval)' if c.needs_approval else '':<12} {c.why}")
            print(f"\n[3/4] Saving {sum(c.decision == 'update' for c in changes)} changes (approval: {args.approval})")
            gate.reading = False
            actions = act_scripted(browser, urls, changes) if args.planner == "scripted" else act_with_model(browser, urls, changes, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

        print("\n[4/4] Re-reading both portals")
        after = live_listings(urls, cookies)
        saves = {p: [s["sku"] for s in a.state.saves] for p, a in apps.items()}
    problems = []
    for c in changes:
        now = after.get((c.portal, c.sku), {})
        if c.decision == "update" and c.outcome != "declined":
            c.outcome = "done" if matches(c.portal, now, c.target) else f"not done ({c.outcome})"
            problems += [] if c.outcome == "done" else [f"{c.portal} {c.sku}: {c.outcome}"]
        elif now != before.get((c.portal, c.sku)):
            problems.append(f"{c.portal} {c.sku}: changed although the plan says {c.decision}")
    for p, skus in saves.items():
        problems += [f"{p} {s}: saved {skus.count(s)} times" for s in set(skus) if skus.count(s) > 1]
    _write(out, changes, notes, problems, gate, args, run_id)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    return 1 if problems else 0


def _write(out, changes, notes, problems, gate, args, run_id) -> None:
    lines = [f"# Marketplace sync, run {run_id}", "", f"Planner: {args.planner} | Approval: {args.approval}", "",
             "| Marketplace | SKU | Decision | Why | Result |", "|---|---|---|---|---|"]
    for c in changes:
        res = c.outcome if c.decision == "update" else "-"
        lines.append(f"| {NAMES[c.portal]} | {c.sku} | {c.decision}{' (approval)' if c.needs_approval else ''} | {c.why} | {res} |")
    if notes:
        lines += ["", "## For the catalogue team", ""] + [f"- {n}" for n in notes]
    if problems:
        lines += ["", "## Problems", ""] + [f"- {p}" for p in problems]
    if gate.refused:
        lines += ["", "## Refused by the change gate", ""] + [f"- {w}" for w in gate.refused]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"changes": as_dicts(changes), "notes": notes, "problems": problems,
                                                 "decisions": gate.decisions, "refused": gate.refused,
                                                 "outcomes": {f"{c.portal}/{c.sku}": (c.outcome if c.decision == "update" else c.decision) for c in changes}},
                                                indent=2))


if __name__ == "__main__":
    sys.exit(main())
