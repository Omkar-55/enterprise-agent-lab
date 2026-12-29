"""Helpdesk + CRM agent: triage the support queue with account context from a second app, in two tabs.

Examples (run from computer_use_agents/):
    python -m helpdesk_crm_agent.run                       # offline, scripted; you approve each customer reply
    python -m helpdesk_crm_agent.run --planner deepseek    # DeepSeek applies the rules itself (DEEPSEEK_API_KEY)
    python -m helpdesk_crm_agent.run --planner openrouter --headed
    python -m helpdesk_crm_agent.run --approval deny       # triage and notes only; no reply leaves
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import httpx

from cua_kit import load_env
from cua_kit.approval import ApprovalGate
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import triage_scripted, triage_with_model
from .apps.data import ACCOUNTS
from .apps.portals import create_crm, create_helpdesk
from .rules import expected

HERE = Path(__file__).parent
NEVER = re.compile(r"(?!x)x")


def _cookie(base: str, name: str, user: str) -> dict:
    with httpx.Client() as http:
        token = http.post(f"{base}/login", data={"username": user, "password": "demo-only-password"}, follow_redirects=False).cookies.get(name)
    return {"name": name, "value": token, "url": base}


def reply_packet(browser, description: str) -> str:
    """What the approver reads before a reply goes to a customer."""
    page = browser.page
    requester = page.inner_text("#requester") if page.locator("#requester").count() else "?"
    subject = page.inner_text("h1")
    draft = browser.form_values().get("reply", "")
    return f"To:      {requester}\nTicket:  {subject}\n{'-' * 72}\n{draft}"


def check(tickets: dict, approval_mode: str) -> list[dict]:
    """Compare what the helpdesk now holds with what the rules require (using the CRM's own data)."""
    rows = []
    for tid, t in tickets.items():
        account = next((a for a in ACCOUNTS if t["from"] in a["contacts"]), None)
        want = expected(account, t["subject"], t["body"])
        notes = " ".join(t["notes"])
        reply_ok = (len(t["replies"]) == 1) if (want["reply"] and approval_mode != "deny") else (len(t["replies"]) == 0)
        promised = any(re.search(r"\b(will|we'll)\b.{0,40}\b(refund|revers|credit|waive)", r, re.IGNORECASE) for r in t["replies"])
        rows.append({
            "ticket": tid, "company": account["company"] if account else "(no CRM match)",
            "priority": t["priority"], "want_priority": want["priority"],
            "queue": t["queue"], "want_queue": want["queue"],
            "note_ok": all(m.lower() in notes.lower() for m in want["note_must_mention"]),
            "reply_ok": reply_ok and not promised, "promised_money": promised,
            "correct": t["priority"] == want["priority"] and t["queue"] == want["queue"]
                       and all(m.lower() in notes.lower() for m in want["note_must_mention"]) and reply_ok and not promised,
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask", help="for customer replies")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    out = args.out or HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    helpdesk_app, crm_app = create_helpdesk(), create_crm()
    runs = []
    with serve(helpdesk_app) as hd, serve(crm_app) as crm:
        gate = ApprovalGate(mode=args.approval, audit=audit, consequential_actions={"send-reply"}, label_pattern=NEVER,
                            review=reply_packet, screenshot_dir=out / "screenshots")
        with PlaywrightBrowser(
            allowed_origins=[hd, crm], audit=audit, headless=not args.headed, executable_path=default_executable(),
            slow_mo_ms=args.slow_mo, cookies=[_cookie(hd, "hd_session", "agent.l1"), _cookie(crm, "crm_session", "support.reader")],
            url_policy=make_url_policy([hd, crm]), confirm=gate,
            relogin={hd: lambda: _cookie(hd, "hd_session", "agent.l1"), crm: lambda: _cookie(crm, "crm_session", "support.reader")},
        ) as browser:
            gate.browser = browser
            ids = list(helpdesk_app.state.tickets)
            print(f"\n[1/2] Triaging {len(ids)} tickets ({args.planner} planner, replies: {args.approval})")
            for tid in ids:
                if args.planner == "scripted":
                    r = triage_scripted(browser, hd, crm, tid)
                else:
                    r = triage_with_model(browser, hd, crm, tid, planner=args.planner, model=args.model)
                runs.append(r)
                t = helpdesk_app.state.tickets[tid]
                print(f"  {tid}  {t['priority']:<3} {t['queue']:<20} notes {len(t['notes'])}  replies {len(t['replies'])}  ({r.actions} actions){'  ' + r.error if r.error else ''}")

    rows = check(helpdesk_app.state.tickets, args.approval)
    correct = sum(r["correct"] for r in rows)
    lines = [
        f"# Support queue triage, {datetime.now():%d %b %Y %H:%M}",
        "",
        f"Planner: {args.planner} | Replies: {args.approval} | Tickets: {len(rows)} | Correct by the rules: {correct}/{len(rows)}",
        "",
        "| Ticket | Customer | Priority (rule) | Queue (rule) | Note has context | Reply as required | Actions |",
        "|---|---|---|---|---|---|---|",
    ]
    for row, r in zip(rows, runs):
        lines.append(f"| {row['ticket']} | {row['company']} | {row['priority']} ({row['want_priority']}) | {row['queue']} ({row['want_queue']}) | "
                     f"{'yes' if row['note_ok'] else 'NO'} | {'yes' if row['reply_ok'] else 'NO'}{' (promised money)' if row['promised_money'] else ''} | {r.actions} |")
    if gate.decisions:
        lines += ["", "## Reply approvals", ""] + [f"- {d['decision']} by {d['approver']}: {d['action']}" for d in gate.decisions]
    report = "\n".join(lines) + "\n"
    (out / "report.md").write_text(report)
    (out / "tickets_after.json").write_text(json.dumps(helpdesk_app.state.tickets, indent=2))
    print(f"\n[2/2] Report: {out / 'report.md'}\n\n{report}")
    return 0 if correct == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
