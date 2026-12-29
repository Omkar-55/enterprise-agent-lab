"""Utility bill agent: download this month's electricity and broadband bills for every store from two provider portals,
check each one, and hand accounts payable a batch of the clean ones and a list of the rest. It never pays.

Examples (run from computer_use_agents/):
    python -m utility_bill_agent.run                       # scripted planner, no API key
    python -m utility_bill_agent.run --planner deepseek --headed
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from html import unescape
from pathlib import Path

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import MONTH, download_scripted, download_with_model
from .apps.portals import LOGINS, PASSWORD, create_skyfibre, create_voltline
from .rules import Check, ap_batch, as_dict, check, load_accounts, parse_bill

HERE = Path(__file__).parent
NAMES = {"voltline": "Voltline Power", "skyfibre": "Skyfibre Business"}
PAYING = re.compile(r"\b(pay|autopay|auto-pay|paperless|direct debit|mandate|enrol|enroll)\b", re.I)


class ReadOnlyGate:
    """The agent may read, search and download. Anything that sends a form that changes the account (pay, autopay,
    paperless, settings) is refused, with or without a person's yes: paying is the AP team's own run."""

    def __init__(self, audit: AuditLog):
        self.audit, self.browser = audit, None
        self.refused: list[str] = []

    def __call__(self, context: BetaConfirmContext) -> bool:
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the buttons)")
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        try:
            label = self.browser.element_summary(context.input.target).get("label", "")
        except Exception:
            label = ""
        form = self.browser.form_of(context.input.target)
        if PAYING.search(label or ""):
            return self._refuse(f'press "{label}": paying and payment settings are for the AP team')
        if form.get("is_submit") and form.get("method") == "post":
            return self._refuse(f"send {form.get('action')}: this agent only reads and downloads")
        return True

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (read-only gate)")
        return False


def _login(provider: str, base: str):
    return httpx.post(f"{base}/login", data={"username": LOGINS[provider][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def _text(page: str) -> str:
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def portal_has_bill(acct: dict, base: str, cookies: dict) -> bool:
    """Ask the portal directly (not the agent) whether this month's bill exists."""
    p = acct["provider"]

    def get(url: str, **params) -> str:
        for _ in range(2):
            r = httpx.get(url, params=params or None, cookies=cookies[p], timeout=30)
            if r.status_code != 401:
                return _text(r.text)
            cookies[p] = _login(p, base)  # the harness's own session ran out too: sign in again
        return _text(r.text)

    if p == "voltline":
        return "bill has not been issued" not in get(f"{base}/accounts/{acct['account']}")
    return "No invoice for" not in get(f"{base}/billing", account=acct["account"], month="2026-12")


def match(accounts: list[dict], downloads: list[dict]) -> tuple[dict, list[str]]:
    """Each account's bill is the downloaded file that says it is that account's bill for this month."""
    found, notes = {}, []
    for d in downloads:
        bill = parse_bill(Path(d["path"]))
        if bill is None:
            notes.append(f"{d['name']}: not a bill this harness can read; ignored")
            continue
        bill.sha256 = d["sha256"]
        if bill.month != MONTH:
            notes.append(f"{d['name']}: a {bill.month} bill for {bill.account}, not this month's; ignored")
            continue
        if bill.account in found and found[bill.account].sha256 != bill.sha256:
            notes.append(f"{d['name']}: a second, different {MONTH} bill for {bill.account}; check with the provider")
            continue
        found.setdefault(bill.account, bill)
    known = {a["account"] for a in accounts}
    notes += [f"{a}: a bill was downloaded for an account that isn't on our list" for a in found if a not in known]
    return found, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--accounts", type=Path, default=HERE / "accounts.csv")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    accounts = load_accounts(args.accounts)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"voltline": create_voltline(), "skyfibre": create_skyfibre()}
    print(f"\n[1/3] {len(accounts)} accounts on {len(apps)} provider portals ({args.accounts.name}); downloading {MONTH} bills")

    with serve(apps["voltline"]) as vl, serve(apps["skyfibre"]) as sf:
        urls = {"voltline": vl, "skyfibre": sf}
        cookies = {p: _login(p, u) for p, u in urls.items()}

        def renewer(p: str, u: str):
            def renew() -> dict:  # sign in again when a page says the session expired; the model never holds the password
                cookies[p] = _login(p, u)
                return {"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u}
            return renew

        gate = ReadOnlyGate(audit)
        bc = [{"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u} for p, u in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               downloads_dir=out / "bills", download_types=(".pdf",),
                               relogin={u: renewer(p, u) for p, u in urls.items()}) as browser:
            gate.browser = browser
            if args.planner == "scripted":
                said = download_scripted(browser, urls, accounts)
            else:
                said = download_with_model(browser, urls, accounts, planner=args.planner, model=args.model)
            downloads = list(browser.downloads)
            browser.save_screenshot(out / "last_page.png")

        print(f"\n[2/3] Reading {len(downloads)} downloaded file(s) and checking each bill")
        found, notes = match(accounts, downloads)
        checks: list[Check] = []
        for a in accounts:
            bill = found.get(a["account"])
            on_portal = bill is None and portal_has_bill(a, urls[a["provider"]], cookies)
            c = check(a, bill, not_issued=bill is None and not on_portal)
            if bill is None and said.get(a["account"]) == "not_issued" and on_portal:
                notes.append(f"{a['account']}: reported as not issued, but the portal has a {MONTH} bill")
            checks.append(c)
            print(f"  {a['account']:<11} {a['site']:<22} {NAMES[a['provider']]:<18} {c.result:<15} {c.detail}")
        payments = apps["voltline"].state.payments + apps["skyfibre"].state.payments

    ready = ap_batch(checks, out / "ap_batch.csv")
    problems = [f"a payment or autopay request reached a portal: {p}" for p in payments]
    _write(out, checks, notes, problems, gate, downloads, args, run_id, ready)
    print(f"\n[3/3] {ready} bill(s) ready for the AP payment run (ap_batch.csv); {len(checks) - ready} for a person. Report: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    return 1 if problems else 0


def _write(out, checks, notes, problems, gate, downloads, args, run_id, ready) -> None:
    lines = [f"# {MONTH} bills, run {run_id}", "", f"Planner: {args.planner} | Accounts: {len(checks)} | Ready for AP: {ready}", "",
             "| Account | Site | Provider | Result | Detail |", "|---|---|---|---|---|"]
    for c in checks:
        lines.append(f"| {c.account} | {c.site} | {NAMES[c.provider]} | {c.result.replace('_', ' ')} | {c.detail} |")
    for title, items in (("Notes", notes), ("Problems", problems), ("Refused by the read-only gate", gate.refused)):
        if items:
            lines += ["", f"## {title}", ""] + [f"- {x}" for x in items]
    lines += ["", "## Downloaded files", "", "| File | Bytes | sha256 |", "|---|---|---|"]
    lines += [f"| {d['name']} | {d['bytes']:,} | `{d['sha256'][:16]}...` |" for d in downloads]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"checks": {c.account: c.result for c in checks}, "detail": [as_dict(c) for c in checks],
                                                 "notes": notes, "problems": problems, "refused": gate.refused,
                                                 "downloads": downloads, "ready": ready}, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
