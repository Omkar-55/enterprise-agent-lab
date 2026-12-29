"""Invoice entry agent: vendor invoice PDFs in, posted AP documents (and an exception queue) out.

Examples (run from computer_use_agents/):
    python -m invoice_entry_agent.run                       # offline: rule-based extraction + scripted browser steps
    python -m invoice_entry_agent.run --planner openrouter  # any OpenRouter model drives the browser (OPENROUTER_API_KEY)
    python -m invoice_entry_agent.run --planner deepseek    # DeepSeek drives it from the page outline (DEEPSEEK_API_KEY)
    python -m invoice_entry_agent.run --planner claude --extractor claude --headed   # Anthropic native toolset
    python -m invoice_entry_agent.run --approval approve    # no prompts (CI); every approval is still logged
    python -m invoice_entry_agent.run --approval deny       # dry run: everything except the final submit
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

from cua_kit import load_env
from cua_kit.approval import ApprovalGate
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import Outcome, key_scripted, key_with_claude, key_with_llm, portal_record, review_packet
from .extract import extract_offline, extract_with_claude, extract_with_llm, validate
from .portal.app import create_app
from .portal.data import USERS

HERE = Path(__file__).parent


def portal_session_cookie(base_url: str, user: str, password: str) -> list[dict]:
    """The harness signs in, not the model: the agent's browser gets a session cookie and never sees a password."""
    with httpx.Client(follow_redirects=False) as http:
        resp = http.post(f"{base_url}/login", data={"username": user, "password": password})
        token = resp.cookies.get("ll_session")
    if not token:
        raise SystemExit("Could not sign in to the portal with the configured service account.")
    return [{"name": "ll_session", "value": token, "url": base_url}]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--invoices", type=Path, default=HERE / "sample_invoices")
    ap.add_argument("--planner", choices=["scripted", "openrouter", "deepseek", "claude"], default="scripted",
                    help="scripted: no key. openrouter/deepseek: OpenAI-compatible model. claude: Anthropic browser toolset")
    ap.add_argument("--extractor", choices=["offline", "openrouter", "deepseek", "claude"], default="offline")
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--model", default=None, help="model id for the chosen planner (defaults per provider)")
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--slow-mo", type=int, default=0, help="milliseconds between browser actions, for demos")
    ap.add_argument("--out", type=Path, default=None, help="run folder (default runs/<timestamp>)")
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    out = args.out or HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")

    # 1. Extract + validate -------------------------------------------------------------------------
    pdfs = sorted(args.invoices.glob("*.pdf"))
    print(f"\n[1/3] Reading {len(pdfs)} invoice PDFs with the {args.extractor} extractor")
    checked = []
    for pdf in pdfs:
        if args.extractor == "claude":
            inv = extract_with_claude(pdf)
        elif args.extractor in ("openrouter", "deepseek"):
            inv = extract_with_llm(pdf, provider=args.extractor)
        else:
            inv = extract_offline(pdf)
        c = validate(inv)
        checked.append(c)
        flag = "ready" if c.ok else "EXCEPTION"
        print(f"  {pdf.name:<42} {inv.invoice_number:<18} total {inv.total:>12,.2f}  {flag}")
        for issue in c.issues:
            print(f"      - {issue}")
    (out / "extracted.json").write_text(json.dumps([c.model_dump() for c in checked], indent=2))
    ready = [c for c in checked if c.ok]
    exceptions = [c for c in checked if not c.ok]

    # 2. Key the ready ones ---------------------------------------------------------------------------
    outcomes: list[Outcome] = []
    print(f"\n[2/3] Keying {len(ready)} invoices into LedgerLine AP 7 ({args.planner} planner, approval: {args.approval})")
    with serve(create_app()) as base_url:
        user = next(iter(USERS))
        cookies = portal_session_cookie(base_url, user, USERS[user])
        gate = ApprovalGate(
            mode=args.approval,
            audit=audit,
            consequential_actions={"submit-payment"},
            guarded_paths=("/invoices/review/",),
            screenshot_dir=out / "screenshots",
        )
        with PlaywrightBrowser(
            allowed_origins=[base_url],
            audit=audit,
            headless=not args.headed,
            cookies=cookies,
            executable_path=default_executable(),
            slow_mo_ms=args.slow_mo,
            url_policy=make_url_policy([base_url]),
            confirm=gate,
            relogin={base_url: lambda: portal_session_cookie(base_url, user, USERS[user])[0]},
        ) as browser:
            gate.browser = browser
            for c in ready:
                gate.review = review_packet(portal_record(c))
                print(f"\n  > {c.invoice.invoice_number} ({c.invoice.vendor_name})")
                if args.planner == "claude":
                    o = key_with_claude(browser, base_url, c, model=args.model or "claude-opus-5-6", effort=args.effort)
                elif args.planner in ("openrouter", "deepseek"):
                    o = key_with_llm(browser, base_url, c, provider=args.planner, model=args.model)
                else:
                    o = key_scripted(browser, base_url, c)
                    if o.status == "failed" and not o.notes.startswith("after submit"):
                        # Start this invoice again once: a lost session or a half-loaded page leaves an empty form.
                        first = o
                        o = key_scripted(browser, base_url, c)
                        o.recoveries = first.recoveries + [f"restarted the invoice after: {first.notes[:80]}"] + o.recoveries
                        o.attempts = 2
                browser.save_screenshot(out / "screenshots" / f"final_{_slug(o.invoice_number)}.png")
                outcomes.append(o)
                print(f"    {o.status}{' ' + o.document_number if o.document_number else ''}  ({o.actions} actions, {o.seconds}s) {o.notes}")

    # 3. Report -----------------------------------------------------------------------------------------
    report = _report(checked, exceptions, outcomes, gate.decisions, args)
    (out / "report.md").write_text(report)
    (out / "outcomes.json").write_text(json.dumps([o.__dict__ for o in outcomes], indent=2))
    print(f"\n[3/3] Run report: {out / 'report.md'}\n      Audit trail: {out / 'audit.jsonl'}")
    print("\n" + report)
    return 0


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in s)


def _report(checked, exceptions, outcomes, decisions, args) -> str:
    posted = [o for o in outcomes if o.status == "posted"]
    lines = [
        f"# Invoice entry run, {datetime.now():%d %b %Y %H:%M}",
        "",
        f"Planner: {args.planner} | Extractor: {args.extractor} | Approval mode: {args.approval}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Invoices received | {len(checked)} |",
        f"| Posted | {len(posted)} |",
        f"| Rejected by portal | {sum(o.status == 'rejected_by_portal' for o in outcomes)} |",
        f"| Declined by approver | {sum(o.status == 'declined_by_approver' for o in outcomes)} |",
        f"| Failed | {sum(o.status == 'failed' for o in outcomes)} |",
        f"| Stopped before keying (exception queue) | {len(exceptions)} |",
        f"| Straight-through rate | {len(posted) / max(1, len(checked)):.0%} |",
        f"| Browser actions per posted invoice | {sum(o.actions for o in posted) / max(1, len(posted)):.1f} |",
        "",
        "## Outcomes",
        "",
        "| Invoice | Status | Document | Actions | Seconds | Notes |",
        "|---|---|---|---|---|---|",
    ]
    for o in outcomes:
        lines.append(f"| {o.invoice_number} | {o.status} | {o.document_number or '-'} | {o.actions} | {o.seconds} | {o.notes or ''} |")
    if exceptions:
        lines += ["", "## Exception queue (needs a person)", ""]
        for c in exceptions:
            lines.append(f"- **{c.invoice.invoice_number}** ({c.invoice.source_file}): " + " ".join(c.issues))
    if decisions:
        lines += ["", "## Approvals", ""]
        for d in decisions:
            lines.append(f"- {d['decision']} by {d['approver']}: {d['action']}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
