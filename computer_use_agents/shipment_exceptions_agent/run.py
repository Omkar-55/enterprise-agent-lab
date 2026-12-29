"""Shipment exceptions: check every open order's waybill on two carrier portals and list what needs action.

Examples (run from computer_use_agents/):
    python -m shipment_exceptions_agent.run                     # offline, scripted
    python -m shipment_exceptions_agent.run --planner deepseek  # DeepSeek reads the portals (DEEPSEEK_API_KEY)
    python -m shipment_exceptions_agent.run --as-of "2026-12-29 12:00"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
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

from .agent import collect_scripted, collect_with_model
from .apps.portals import LOGINS, PASSWORD, create_coastal, create_swiftline
from .tracking import Order, Result, classify, ground, load_orders

HERE = Path(__file__).parent
CARRIERS = {"swiftline": "Swiftline Express", "coastal": "Coastal Cargo"}


class ReadOnlyGuard:
    """Tracking is read-only: requests to the carrier (reschedule, change address) are refused before they run."""

    def __init__(self, audit: AuditLog) -> None:
        self.audit, self.browser, self.refused = audit, None, []

    def __call__(self, context: BetaConfirmContext) -> bool:
        what = None
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            what = "press Enter (use the buttons)"
        elif context.member in ("left_click", "double_click") and self.browser is not None:
            form = self.browser.form_of(context.input.target)
            if form.get("method") == "post" and form.get("is_submit"):
                el = self.browser.element_summary(context.input.target)
                what = f"click \"{el.get('text') or el.get('label')}\""
        if what:
            self.refused.append(what)
            self.audit.approval(context.member, what, "refused", "policy (read-only tracking)")
            return False
        return True


def _renewer(app: str, base: str, cookies: dict):
    """Sign in again for the browser and for the harness's own reads (they share the session); the model never holds it."""
    def renew() -> dict:
        cookies[app] = httpx.post(f"{base}/login", data={"username": LOGINS[app][1], "password": PASSWORD},
                                  follow_redirects=False, timeout=30).cookies
        return {"name": LOGINS[app][0], "value": cookies[app].get(LOGINS[app][0]), "url": base}
    return renew


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orders", type=Path, default=HERE / "orders.csv")
    ap.add_argument("--as-of", default="2026-12-29 12:00", help="'YYYY-MM-DD HH:MM'; use 'now' for the clock")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    as_of = datetime.now() if args.as_of == "now" else datetime.strptime(args.as_of, "%Y-%m-%d %H:%M")
    orders = load_orders(args.orders)
    awbs = {c: [o.awb for o in orders if o.carrier == c] for c in CARRIERS}

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"swiftline": create_swiftline(), "coastal": create_coastal()}
    with serve(apps["swiftline"]) as sw, serve(apps["coastal"]) as cc:
        urls = {"swiftline": sw, "coastal": cc}
        cookies = {c: httpx.post(f"{b}/login", data={"username": LOGINS[c][1], "password": PASSWORD}, follow_redirects=False).cookies
                   for c, b in urls.items()}
        guard = ReadOnlyGuard(audit)
        bc = [{"name": LOGINS[c][0], "value": cookies[c].get(LOGINS[c][0]), "url": b} for c, b in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=guard,
                               relogin={b: _renewer(c, b, cookies) for c, b in urls.items()}) as browser:
            guard.browser = browser
            print(f"\n[1/3] Tracking {len(orders)} shipments on {len(urls)} carrier portals with the {args.planner} planner")
            if args.planner == "scripted":
                records, actions = collect_scripted(browser, urls, awbs)
            else:
                records, actions = collect_with_model(browser, urls, awbs, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

        print("\n[2/3] Checking every status against the page it was read on")
        carrier_of = {o.awb: o.carrier for o in orders}
        verified, problems = {}, []
        for awb, rec in records.items():
            c = carrier_of[awb]
            if urlsplit(rec.get("url", ""))._replace(path="", query="", fragment="").geturl() != urls[c]:
                problems.append(f"{awb}: cited page is not on {CARRIERS[c]}")
                continue
            errs = ground(rec, httpx.get(rec["url"], cookies=cookies[c]).text)
            problems += [f"{awb}: {e}" for e in errs]
            if not errs:
                verified[awb] = rec
        for p in problems:
            print(f"  ! {p}")

    result = classify(orders, verified, as_of)
    _write(out, orders, verified, result, problems, guard.refused, args, run_id, actions, as_of)
    print(f"\n[3/3] Report: {out / 'exceptions.md'}\n")
    print((out / "exceptions.md").read_text())
    sent = sum(len(a.state.requests) for a in apps.values())
    assert sent == 0, "tracking must not send requests to the carrier"
    complete = not problems and len(verified) == len(orders)
    return 0 if complete else 2


WHO = {"customer": "Tell the customer", "carrier": "Chase the carrier", "us": "Our team", "nobody": "-"}
NEXT = {
    "address_issue": "Ask the customer for the full address today; then update it with the carrier yourself.",
    "customs_hold": "Send the commercial invoice copy to the carrier's customs desk.",
    "stale": "Ask the carrier for a trace: no scan in over two days.",
    "not_picked_up": "Ask the carrier to collect it, or rebook with the other carrier.",
    "at_risk": "Send the customer the new expected date before the promise is missed.",
    "delivered_late": "Review the late-delivery credit owed under the Gold terms.",
    "exception": "Ask the carrier what the exception is and when it clears.",
    "not_checked": "Check by hand; the status could not be verified.",
}


def _write(out: Path, orders: list[Order], records: dict, result: Result, problems: list[str], refused: list[str], args, run_id: str,
           actions: int, as_of: datetime) -> None:
    by = {o.order_id: o for o in orders}
    act = [f for f in result.findings if f.kind in NEXT and f.who != "nobody"]
    lines = [f"# Shipment exceptions, {as_of:%d %b %Y %H:%M}", "",
             f"Run {run_id} | Planner: {args.planner} | Browser actions: {actions} | Shipments: {len(orders)} | Need action: "
             f"{len({f.order_id for f in act})}", ""]
    if problems:
        lines += ["**Some statuses could not be verified on the carrier's page; those orders are listed as not checked.**", ""] + \
                 [f"- {p}" for p in problems] + [""]
    lines += ["| Order | Customer | Tier | Carrier / waybill | Promised | Finding | Detail | Who acts | Next step |", "|---|---|---|---|---|---|---|---|---|"]
    rank = {"customer": 0, "us": 1, "carrier": 2, "nobody": 3}
    for f in sorted(result.findings, key=lambda f: (rank[f.who], f.order_id)):
        o = by[f.order_id]
        lines.append(f"| {o.order_id} | {o.customer} | {o.tier} | {CARRIERS[o.carrier]} {o.awb} | {o.promised:%d %b} | "
                     f"{f.kind.replace('_', ' ')} | {f.detail} | {WHO[f.who]} | {NEXT.get(f.kind, '')} |")
    if refused:
        lines += ["", "Refused by policy (read-only tracking): " + "; ".join(refused)]
    (out / "exceptions.md").write_text("\n".join(lines) + "\n")
    (out / "tracking.json").write_text(json.dumps(records, indent=2))
    (out / "findings.json").write_text(json.dumps([f.__dict__ for f in result.findings], indent=2))

    drafts = out / "customer_drafts"
    drafts.mkdir(exist_ok=True)
    for oid in sorted({f.order_id for f in result.findings if f.who == "customer"}):
        o, fs = by[oid], [f for f in result.findings if f.order_id == oid and f.who == "customer"]
        body = [f"To: {o.email}", f"Subject: Your order {o.order_id}: delivery update", "", "Hello,", ""]
        for f in fs:
            if f.kind == "address_issue":
                body.append(f"The courier ({CARRIERS[o.carrier]}, waybill {o.awb}) couldn't deliver because the address is missing the "
                            "building number. Could you reply with the full delivery address so we can pass it on today?")
            elif f.detail.startswith("carrier expects"):
                new_date = f.detail.split("carrier expects ")[1].split(",")[0]
                body.append(f"Your order is with {CARRIERS[o.carrier]} (waybill {o.awb}). The courier now expects to deliver it on "
                            f"{new_date}, later than the {o.promised:%d %b} date we gave you. We're following it up with them.")
            else:
                body.append(f"Your order is with {CARRIERS[o.carrier]} (waybill {o.awb}). The courier hasn't updated its tracking for a "
                            f"few days, so it may not arrive by {o.promised:%d %b} as we promised. We've asked them to trace it and "
                            "will send you a firm date as soon as we have one.")
        body += ["", "Sorry for the trouble,", "Customer service"]
        (drafts / f"{oid}.txt").write_text("\n".join(body) + "\n")


if __name__ == "__main__":
    sys.exit(main())
