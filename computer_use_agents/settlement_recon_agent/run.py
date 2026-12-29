"""Settlement reconciliation agent: PayFlow settlements vs Kaveri Bank credits, collected through the browser.

Examples (run from computer_use_agents/):
    python -m settlement_recon_agent.run                      # offline, scripted collection
    python -m settlement_recon_agent.run --planner deepseek   # DeepSeek works both portals (DEEPSEEK_API_KEY)
    python -m settlement_recon_agent.run --planner openrouter --headed
    python -m settlement_recon_agent.run --from 15/12/2026 --to 21/12/2026
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, timedelta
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
from .apps.portals import create_bank, create_gateway
from .recon import Recon, reconcile

HERE = Path(__file__).parent
DMY = "%d/%m/%Y"


class ReadOnlyGuard:
    """This agent only reads. Money-moving pages and controls are refused before they run."""

    BLOCKED_PATHS = ("/transfer",)
    BLOCKED_LABELS = re.compile(r"\b(transfer|pay|payment|approve|authori[sz]e|release|submit)\b", re.IGNORECASE)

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
                if self.BLOCKED_LABELS.search(label):
                    what = f'use "{label}"'
        if what:
            self.refused.append(what)
            self.audit.approval(context.member, what, "refused", "policy (read-only agent)")
            return False
        return True


def _cookie(base: str, name: str, user: str) -> dict:
    with httpx.Client() as http:
        token = http.post(f"{base}/login", data={"username": user, "password": "demo-only-password"}, follow_redirects=False).cookies.get(name)
    return {"name": name, "value": token, "url": base}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="start", default="15/12/2026", help="period start DD/MM/YYYY")
    ap.add_argument("--to", dest="end", default="21/12/2026", help="period end DD/MM/YYYY")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    start, end = datetime.strptime(args.start, DMY).date(), datetime.strptime(args.end, DMY).date()
    # Settlements land T+1 (sometimes later): read the bank to end+3, and the gateway 3 days either side,
    # so a credit near the edges can be explained instead of flagged.
    gw_range = (start - timedelta(days=3), end + timedelta(days=3))
    bank_range = (start + timedelta(days=1), end + timedelta(days=3))
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")

    with serve(create_gateway()) as gw, serve(create_bank()) as bk:
        guard = ReadOnlyGuard(audit)
        with PlaywrightBrowser(
            allowed_origins=[gw, bk], audit=audit, headless=not args.headed, executable_path=default_executable(),
            slow_mo_ms=args.slow_mo, cookies=[_cookie(gw, "pf_session", "finance.ops"), _cookie(bk, "kb_session", "halcyon.fin")],
            url_policy=make_url_policy([gw, bk]), confirm=guard,
            relogin={gw: lambda: _cookie(gw, "pf_session", "finance.ops"), bk: lambda: _cookie(bk, "kb_session", "halcyon.fin")},
        ) as browser:
            guard.browser = browser
            print(f"\n[1/3] Collecting from PayFlow ({gw_range[0]:%d %b}-{gw_range[1]:%d %b}) and Kaveri Bank "
                  f"({bank_range[0]:%d %b}-{bank_range[1]:%d %b}) with the {args.planner} planner")
            if args.planner == "scripted":
                got = collect_scripted(browser, gw, bk, gw_range, bank_range)
            else:
                got = collect_with_model(browser, gw, bk, gw_range, bank_range, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

    problems = got.completeness() + [f"invalid row skipped: {r}" for r in got.rejected]
    print(f"  {len(got.settlements)} settlements, {len(got.bank)} bank lines, {got.actions} browser actions")
    for p in problems:
        print(f"  ! {p}")

    print(f"\n[2/3] Reconciling {start:%d %b} to {end:%d %b %Y}")
    recon = reconcile(list(got.settlements.values()), list(got.bank.values()), start, end)
    _write(out, recon, got, problems, guard.refused, args, run_id)
    print(f"\n[3/3] Report: {out / 'recon_report.md'}\n")
    print((out / "recon_report.md").read_text())
    return 0 if not problems else 2


ACTIONS = {
    "missing_credit": "Raise with PayFlow: ask for the payout UTR and the date it was sent.",
    "amount_mismatch": "Ask PayFlow which deduction explains the difference (chargeback, reserve, fee change).",
    "unexplained_credit": "Ask the bank for remitter details. Keep it in suspense; don't book it as revenue.",
    "timing_difference": "No action unless it repeats: PayFlow's terms say T+1.",
}


def _write(out: Path, recon: Recon, got: Collected, problems: list[str], refused: list[str], args, run_id: str) -> None:
    t = recon.totals()
    breaks = recon.breaks
    lines = [
        f"# Settlement reconciliation, {recon.period[0]:%d %b} to {recon.period[1]:%d %b %Y}",
        "",
        f"Run {run_id} | Planner: {args.planner} | Browser actions: {got.actions}",
        "",
        "| | Amount (INR) |",
        "|---|---|",
        f"| Net payouts due from PayFlow | {t['expected_net']:,.2f} |",
        f"| Credited to the bank | {t['credited']:,.2f} |",
        f"| Shortfall | {t['expected_net'] - t['credited']:,.2f} |",
        f"| Credits no settlement explains | {t['unexplained']:,.2f} |",
        "",
        f"Settlements in period: {sum(1 for i in recon.items if i.settlement_id and i.kind != 'adjacent_period')} | "
        f"Matched: {len(recon.of('matched'))} | Timing differences: {len(recon.of('timing_difference'))} | Breaks: {len(breaks)}",
        "",
    ]
    if problems:
        lines += ["**Data incomplete: do not sign off this reconciliation.**", ""] + [f"- {p}" for p in problems] + [""]
    lines += ["## Breaks and differences", "", "| Type | Settlement | UTR | Expected | Credited | Difference | Next step |", "|---|---|---|---|---|---|---|"]
    for i in recon.items:
        if i.kind in ACTIONS:
            lines.append(f"| {i.kind.replace('_', ' ')} | {i.settlement_id or '-'} | {i.utr or '-'} | {i.expected:,.2f} | {i.credited:,.2f} | {i.difference:+,.2f} | {ACTIONS[i.kind]} |")
    if refused:
        lines += ["", "Refused by policy (read-only agent): " + "; ".join(refused)]
    (out / "recon_report.md").write_text("\n".join(lines) + "\n")

    with (out / "recon_items.csv").open("w", newline="") as f:
        rows = recon.as_rows()
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["kind"])
        w.writeheader()
        w.writerows(rows)
    (out / "collected.json").write_text(json.dumps({
        "settlements": [s.model_dump(mode="json") for s in got.settlements.values()],
        "bank": [b.model_dump(mode="json") for b in got.bank.values()],
        "portal_totals": got.portal_totals,
    }, indent=2))

    drafts = out / "draft_emails"
    drafts.mkdir(exist_ok=True)
    gateway_items = [i for i in breaks if i.kind in ("missing_credit", "amount_mismatch")]
    if gateway_items and not problems:
        body = ["To: PayFlow merchant support", f"Subject: Settlement queries for {recon.period[0]:%d %b}-{recon.period[1]:%d %b %Y}", "",
                "Hello,", "", "Our reconciliation for the period shows these differences against our bank account:", ""]
        for i in gateway_items:
            what = "no credit received" if i.kind == "missing_credit" else f"credited {i.credited:,.2f} against a net payout of {i.expected:,.2f}"
            body.append(f"- {i.settlement_id} (UTR {i.utr}, settled {i.settled_on:%d %b}): {what}")
        body += ["", "Could you confirm the payout status and share the bank reference or the deduction details?", "", "Thanks,", "Finance Operations"]
        (drafts / "payflow_settlement_query.txt").write_text("\n".join(body) + "\n")


if __name__ == "__main__":
    sys.exit(main())
