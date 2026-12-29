"""Supplier price and stock monitor: check two B2B catalogs against the contract price list.

Examples (run from computer_use_agents/):
    python -m supplier_price_monitor.run                       # offline, scripted browsing
    python -m supplier_price_monitor.run --planner deepseek    # DeepSeek does the browsing (DEEPSEEK_API_KEY)
    python -m supplier_price_monitor.run --planner openrouter --headed
    python -m supplier_price_monitor.run --contract my_prices.csv
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import Collected, collect_scripted, collect_with_model
from .apps.portals import PASSWORD, create_indus, create_saffron
from .monitor import Result, analyse, changes, load_contract, page_text, verify

HERE = Path(__file__).parent
SUPPLIERS = {"indus": "Indus Industrial Supply", "saffron": "Saffron Bearings & Tools"}
LOGINS = {"indus": ("indus_session", "tarang.buyer"), "saffron": ("sbt_session", "procurement@tarang")}


class ReadOnlyGuard:
    """The monitor only reads. Cart, basket, checkout and quote actions are refused before they run."""

    BLOCKED_PATHS = ("/cart", "/checkout", "/basket", "/order", "/rfq")
    BLOCKED_LABELS = re.compile(r"\b(add to (cart|basket)|checkout|check out|place order|confirm order|buy|request (a )?quote|order now)\b", re.I)
    BLOCKED_ACTIONS = {"add-to-cart", "add-to-basket", "request-quote", "place-order"}

    def __init__(self, audit: AuditLog) -> None:
        self.audit = audit
        self.browser = None
        self.refused: list[str] = []

    def __call__(self, context: BetaConfirmContext) -> bool:
        what = None
        if context.member == "navigate" and urlsplit(str(context.input.url)).path.startswith(self.BLOCKED_PATHS):
            what = f"open {context.input.url}"
        elif context.member in ("left_click", "double_click", "key", "form_input"):
            target = getattr(context.input, "target", None)
            if target is not None and self.browser is not None:
                el = self.browser.element_summary(target)
                label = el.get("label") or el.get("text") or ""
                if el.get("action") in self.BLOCKED_ACTIONS or self.BLOCKED_LABELS.search(label):
                    what = f'use "{label}"'
        if what:
            self.refused.append(what)
            self.audit.approval(context.member, what, "refused", "policy (read-only monitor)")
            return False
        return True


def _login(base: str, supplier: str) -> httpx.Cookies:
    name, user = LOGINS[supplier]
    with httpx.Client() as http:
        r = http.post(f"{base}/login", data={"username": user, "password": PASSWORD}, follow_redirects=False)
        return r.cookies


def _renewer(supplier: str, base: str, cookies: dict):
    """Sign in again for the browser and for the harness's own re-reads (they share the session)."""
    def renew() -> dict:
        cookies[supplier] = _login(base, supplier)
        name = LOGINS[supplier][0]
        return {"name": name, "value": cookies[supplier].get(name), "url": base}
    return renew


def verify_all(got: Collected, portals: dict[str, str], cookies: dict[str, httpx.Cookies]) -> dict[tuple[str, str], list[str]]:
    """Re-fetch every page the agent cited and check its values are on it (same session, no browser)."""
    out: dict[tuple[str, str], list[str]] = {}
    for (supplier, sku), lst in got.listings.items():
        base = portals[supplier]
        if urlsplit(lst.url)._replace(path="", query="", fragment="").geturl() != base:
            out[(supplier, sku)] = [f"cited page {lst.url} is not on {SUPPLIERS[supplier]}"]
            continue
        try:
            raw = httpx.get(lst.url, cookies=cookies[supplier], timeout=30).text
        except httpx.HTTPError as exc:
            out[(supplier, sku)] = [f"could not re-read {lst.url}: {exc.__class__.__name__}"]
            continue
        out[(supplier, sku)] = verify(lst, sku, page_text(raw))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contract", type=Path, default=HERE / "contract_prices.csv")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--history", type=Path, default=HERE / "runs" / "price_history.json",
                    help="prices from the last run, for the change column (updated after each complete run)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    if not args.contract.exists():
        ap.error(f"no contract price list at {args.contract}: give a CSV with the same columns as {HERE.name}/contract_prices.csv")
    contract = load_contract(args.contract)
    wanted = list(dict.fromkeys([(c.supplier, c.supplier_sku) for c in contract] +
                                [(c.alt_supplier, c.alt_sku) for c in contract if c.alt_supplier]))
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"indus": create_indus(), "saffron": create_saffron()}

    with serve(apps["indus"]) as indus, serve(apps["saffron"]) as saffron:
        portals = {"indus": indus, "saffron": saffron}
        cookies = {s: _login(b, s) for s, b in portals.items()}
        guard = ReadOnlyGuard(audit)
        browser_cookies = [{"name": LOGINS[s][0], "value": cookies[s].get(LOGINS[s][0]), "url": b} for s, b in portals.items()]
        with PlaywrightBrowser(allowed_origins=list(portals.values()), audit=audit, headless=not args.headed,
                               executable_path=default_executable(), slow_mo_ms=args.slow_mo, cookies=browser_cookies,
                               url_policy=make_url_policy(list(portals.values())), confirm=guard,
                               relogin={b: _renewer(s, b, cookies) for s, b in portals.items()}) as browser:
            guard.browser = browser
            print(f"\n[1/3] Reading {len(wanted)} listings on {len(portals)} supplier portals with the {args.planner} planner")
            if args.planner == "scripted":
                got = collect_scripted(browser, portals, wanted)
            else:
                got = collect_with_model(browser, portals, wanted, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

        print(f"  {len(got.listings)} listings reported, {got.actions} browser actions")
        print("\n[2/3] Checking every value against the page it came from, then against the contract")
        verified = verify_all(got, portals, cookies)
        for (s, k), probs in verified.items():
            for p in probs:
                print(f"  ! {s} {k}: {p}")

    result = analyse(contract, got.listings, verified)
    previous = json.loads(args.history.read_text()) if args.history.exists() else {}
    delta = changes(result.prices, previous)
    complete = not result.gaps and not got.rejected
    _write(out, contract, result, delta, got, guard.refused, complete, args, run_id)
    if complete:
        args.history.parent.mkdir(parents=True, exist_ok=True)
        args.history.write_text(json.dumps(result.prices, indent=2))
    print(f"\n[3/3] Report: {out / 'price_report.md'}\n")
    print((out / "price_report.md").read_text())
    orders = sum(len(a.state.orders) + len(a.state.cart) + len(a.state.quotes) for a in apps.values())
    assert orders == 0, "the monitor must never order or request quotes"
    return 0 if complete else 2


LABEL = {"breach": "Price over tolerance", "watch": "Price up, inside tolerance", "below_contract": "Listed under contract",
         "stock": "Stock short", "lead_time": "Lead time over agreed", "discontinued": "Discontinued", "not_listed": "Not listed",
         "switch": "Cheaper verified alternate", "data_gap": "Data gap", "ok": "OK"}
NEXT = {"breach": "Hold POs at the new price; ask the supplier to honour the contract or justify the increase.",
        "watch": "No action; flag if it rises again.", "below_contract": "Check recent invoices were billed at the listed price.",
        "stock": "Ask for a firm dispatch date; check the alternate or safety stock.", "lead_time": "Ask for a firm dispatch date.",
        "discontinued": "Ask for the replacement at the contract price, with a spec sheet.",
        "not_listed": "Ask whether the item is still supplied under the contract.",
        "switch": "Raise with the category buyer: same part, verified price and stock.",
        "data_gap": "Re-run or check by hand before acting on this item.", "ok": ""}


def _write(out: Path, contract, result: Result, delta: dict, got: Collected, refused: list[str], complete: bool, args, run_id: str) -> None:
    by_item = {c.item_code: c for c in contract}
    exposure = sum(f.annual_impact for f in result.of("breach", "watch"))
    saving = -sum(f.annual_impact for f in result.of("switch"))
    lines = [f"# Supplier price and stock check", "", f"Run {run_id} | Planner: {args.planner} | Browser actions: {got.actions} | "
             f"Listings: {len(got.listings)}", ""]
    if not complete:
        lines += ["**Data incomplete: some values could not be verified on the supplier's page. No supplier emails drafted.**", ""]
        lines += [f"- {f.item_code}: {f.detail}" for f in result.gaps] + [f"- rejected: {r}" for r in got.rejected] + [""]
    lines += ["| | INR a year |", "|---|---|", f"| Extra cost at today's listed prices vs contract | {exposure:,.0f} |",
              f"| Saving available from verified alternates | {saving:,.0f} |", "",
              "| Item | Supplier | Finding | Detail | Since last run | Next step |", "|---|---|---|---|---|---|"]
    order = {"gap": 0, "act": 1, "watch": 2, "info": 3}
    for f in sorted(result.findings, key=lambda f: (order[f.severity], f.item_code)):
        c = by_item[f.item_code]
        lines.append(f"| {f.item_code} {c.description} | {SUPPLIERS.get(f.supplier, f.supplier)} | {LABEL[f.kind]} | {f.detail} | "
                     f"{delta.get(f.item_code, '-')} | {NEXT[f.kind]} |")
    if refused:
        lines += ["", "Refused by policy (read-only monitor): " + "; ".join(refused)]
    notes = [l for l in got.listings.values() if l.note]
    if notes:
        lines += ["", "Notes from the agent:"] + [f"- {l.supplier} {l.item_code}: {l.note}" for l in notes]
    (out / "price_report.md").write_text("\n".join(lines) + "\n")
    (out / "listings.json").write_text(json.dumps({f"{s}:{k}": l.model_dump() for (s, k), l in got.listings.items()}, indent=2))
    (out / "findings.json").write_text(json.dumps([f.__dict__ for f in result.findings], indent=2))

    drafts = out / "draft_emails"
    drafts.mkdir(exist_ok=True)
    if not complete:
        return
    per_supplier: dict[str, list] = defaultdict(list)
    for f in result.of("breach", "stock", "lead_time", "discontinued", "not_listed"):
        per_supplier[f.supplier].append(f)
    for supplier, items in per_supplier.items():
        refs = sorted({by_item[f.item_code].contract_ref for f in items})
        body = [f"To: {SUPPLIERS[supplier]} account manager", f"Subject: Contract {', '.join(refs)}: price and availability queries", "",
                "Hello,", "", "Our weekly check of your trade portal against our agreed price list found these points:", ""]
        for f in items:
            c = by_item[f.item_code]
            body.append(f"- {c.supplier_sku} ({c.description}): {f.detail}.")
        body += ["", "Could you confirm the contract prices will be honoured on our open and upcoming orders, and share dates or "
                 "replacements where an item is short or no longer listed?", "", "Thanks,", "Procurement, Tarang Components"]
        (drafts / f"{supplier}_contract_query.txt").write_text("\n".join(body) + "\n")


if __name__ == "__main__":
    sys.exit(main())
