"""Access provisioning agent: carry out today's joiners, movers and leavers in two SaaS admin consoles.

Examples (run from computer_use_agents/):
    python -m access_provisioning_agent.run                        # scripted; you approve privileged grants and removals
    python -m access_provisioning_agent.run --approval approve     # CI / pre-approved batch
    python -m access_provisioning_agent.run --approval deny        # dry run: standard access only, nothing privileged or removed
    python -m access_provisioning_agent.run --planner deepseek --headed
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime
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

from .agent import Readings, act_scripted, act_with_model, read_scripted, read_with_model
from .apps.portals import LOGINS, PASSWORD, create_ledgerly, create_peopledesk, create_tracklane
from .policy import APP_NAMES, Plan, Policy, Step, end_state, make_plan

HERE = Path(__file__).parent


def _terminal_ask(question: str) -> bool:
    try:
        return input(question).strip().lower() in ("y", "yes")
    except EOFError:
        return False


class PlanGate:
    """Confirm hook: a form submit in a console runs only if it is a planned step, and privileged grants and
    removals also need a person's yes. The submit is judged by what the form would send (user, role), not by
    the button label, so a model can't grant something by finding another screen for it."""

    ROUTES = {
        "ledgerly": [(r"^/admin/users$", "invite"), (r"^/admin/users/\d+/role$", "set_role"), (r"^/admin/users/\d+/deactivate$", "deactivate")],
        "tracklane": [(r"^/settings/members$", "invite"), (r"^/settings/members/role$", "set_role"), (r"^/settings/members/remove$", "deactivate")],
    }

    def __init__(self, plan: Plan, origins: dict[str, str], *, mode: str, audit: AuditLog, ask: Callable[[str], bool] | None = None) -> None:
        self.steps = plan.steps
        self.app_of = {v: k for k, v in origins.items()}
        self.mode, self.audit, self.ask = mode, audit, ask or _terminal_ask
        self.browser = None
        self.refused: list[str] = []
        self.decisions: list[dict] = []
        self.reading = True  # phase 1: no writes at all
        self.landed = None   # set by main: does the console already show this step done?

    def __call__(self, context: BetaConfirmContext) -> bool:
        url = context.tab_url or ""
        origin = urlsplit(url)._replace(path="", query="", fragment="").geturl()
        app = self.app_of.get(origin)
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse(f"press Enter on {url} (use the buttons)")
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        form = self.browser.form_of(context.input.target)
        if not form or form.get("method") != "post" or not form.get("is_submit"):
            return True
        if self.reading or app not in self.ROUTES:
            return self._refuse(f"submit {form.get('action')} on {APP_NAMES.get(app, origin)} (read-only)")
        path = urlsplit(form["action"]).path
        action = next((a for rx, a in self.ROUTES[app] if re.match(rx, path)), None)
        f = form.get("fields", {})
        email = (f.get("email") or "").strip().lower()
        role = (f.get("role") or "").strip() or None
        key = (app, action, email, role if action != "deactivate" else None)
        step = next((s for s in self.steps if s.key() == key and (s.outcome in ("pending", "retry") or (
            s.outcome == "submitted" and self.landed and not self.landed(s)))), None)
        if step is not None and step.outcome == "submitted":
            step.outcome = "retry"  # approved, but the press never landed (a notice over the page, an expired session)
        if step is None:
            return self._refuse(f"{APP_NAMES[app]} {action} {email} {role or ''}".strip() + ": not a step in the approved plan")
        if step.outcome == "retry":  # the same step, already approved; the session ran out before it landed
            who = "earlier approval (redone: the first press didn't land)"
            self.decisions.append({"step": step.id, "action": step.describe(), "decision": "approved", "approver": who})
            self.audit.approval(context.member, step.describe(), "approved", who)
        elif step.needs_approval:
            ok, who = self._approve(step)
            self.decisions.append({"step": step.id, "action": step.describe(), "decision": "approved" if ok else "declined", "approver": who})
            self.audit.approval(context.member, step.describe(), "approved" if ok else "declined", who)
            if not ok:
                step.outcome = "declined"
                return False
        step.outcome = "submitted"
        return True

    def _approve(self, step: Step) -> tuple[bool, str]:
        if self.mode == "approve":
            return True, "auto (--approval approve)"
        if self.mode == "deny":
            return False, "auto (--approval deny)"
        packet = "\n".join([
            "=" * 72, f"APPROVAL NEEDED: {step.describe()}", "-" * 72,
            f"Why:     {step.why}", f"Ticket:  {step.ticket}",
            f"Kind:    {'removal of access' if step.action == 'deactivate' else 'privileged role'}", "",
        ])
        return self.ask(packet + "Approve? [y/N] "), "human (terminal)"

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (plan gate)")
        return False


# ----------------------------------------------------------------------------- independent reads (no browser)

def _text(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def console_state(urls: dict[str, str], cookies: dict[str, httpx.Cookies]) -> dict[str, list[dict]]:
    lg = httpx.get(f"{urls['ledgerly']}/admin/users", cookies=cookies["ledgerly"], timeout=30).text
    tl = httpx.get(f"{urls['tracklane']}/settings/members", cookies=cookies["tracklane"], timeout=30).text
    ledgerly = [dict(zip(("name", "email", "role", "status"), map(html.unescape, m)))
                for m in re.findall(r"<tr><td>([^<]+)</td><td>([^<]+@[^<]+)</td><td>([^<]+)</td><td>([^<]+)</td>", lg)]
    tracklane = [{"email": html.unescape(e), "role": r, "status": "Active"} for e, r in re.findall(r'<span class="email">([^<]+) &middot; (\w+)</span>', tl)]
    return {"ledgerly": ledgerly, "tracklane": tracklane}


def check_readings(r: Readings, urls: dict[str, str], cookies: dict[str, httpx.Cookies]) -> list[str]:
    """Every recorded row must be on its page, and the counts must match what each page prints."""
    pages = {
        "directory": (f"{urls['peopledesk']}/directory", "peopledesk", r"(\d+) employees", r.employees),
        "events": (f"{urls['peopledesk']}/lifecycle", "peopledesk", r"(\d+) events", r.events),
        "ledgerly": (f"{urls['ledgerly']}/admin/users", "ledgerly", r"(\d+) users", r.accounts["ledgerly"]),
        "tracklane": (f"{urls['tracklane']}/settings/members", "tracklane", r"Members \((\d+)\)", r.accounts["tracklane"]),
    }
    problems = []
    for name, (url, app, count_rx, rows) in pages.items():
        text = _text(httpx.get(url, cookies=cookies[app], timeout=30).text)
        shown = int(re.search(count_rx, text).group(1))
        if len({row.get("email", "").lower() + row.get("id", "") for row in rows}) != shown:
            problems.append(f"{name}: recorded {len(rows)} rows, the page shows {shown}")
        for row in rows:
            for k in ("email", "role", "id", "to_role"):
                v = (row.get(k) or "").strip()
                if v and v != "-" and v not in text:
                    problems.append(f"{name}: '{v}' is not on the page")
    return problems


def _renewer(app: str, base: str, cookies: dict):
    """Sign in again for the browser and for the harness's own re-reads (they share the session)."""
    def renew() -> dict:
        cookies[app] = _login(base, app)
        name = LOGINS[app][0]
        return {"name": name, "value": cookies[app].get(name), "url": base}
    return renew


def _login(base: str, app: str) -> httpx.Cookies:
    _, user = LOGINS[app]
    return httpx.post(f"{base}/login", data={"username": user, "password": PASSWORD}, follow_redirects=False).cookies


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--policy", type=Path, default=HERE / "access_policy.yaml")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    policy = Policy.load(args.policy)

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"peopledesk": create_peopledesk(), "ledgerly": create_ledgerly(), "tracklane": create_tracklane()}

    with serve(apps["peopledesk"]) as pd, serve(apps["ledgerly"]) as lg, serve(apps["tracklane"]) as tl:
        urls = {"peopledesk": pd, "ledgerly": lg, "tracklane": tl}
        cookies = {a: _login(b, a) for a, b in urls.items()}
        plan = Plan()
        gate = PlanGate(plan, urls, mode=args.approval, audit=audit, ask=ask)
        gate.landed = lambda s: end_state(s, console_state(urls, cookies))
        bcookies = [{"name": LOGINS[a][0], "value": cookies[a].get(LOGINS[a][0]), "url": b} for a, b in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed,
                               executable_path=default_executable(), slow_mo_ms=args.slow_mo, cookies=bcookies,
                               url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               relogin={b: _renewer(a, b, cookies) for a, b in urls.items()}) as browser:
            gate.browser = browser
            print(f"\n[1/4] Reading HR and both consoles with the {args.planner} planner")
            if args.planner == "scripted":
                readings = read_scripted(browser, urls)
            else:
                readings = read_with_model(browser, urls, planner=args.planner, model=args.model)
            problems = check_readings(readings, urls, cookies)
            for p in problems:
                print(f"  ! {p}")
            if problems:
                _write(out, Plan(), readings, gate, {}, problems, args, run_id, 0)
                print(f"\nReadings could not be verified; nothing was changed. Report: {out / 'report.md'}")
                return 2

            built = make_plan(policy, readings.employees, readings.events, readings.accounts)
            plan.steps.extend(built.steps)
            plan.flags.extend(built.flags)
            print(f"\n[2/4] Plan: {len(plan.steps)} steps, {sum(s.needs_approval for s in plan.steps)} need approval; "
                  f"{len(plan.flags)} items for review")
            for s in plan.steps:
                print(f"  {s.id} {s.describe()}{'  [approval]' if s.needs_approval else ''}")

            print(f"\n[3/4] Carrying out the plan (approval: {args.approval})")
            gate.reading = False
            if args.planner == "scripted":
                acts = act_scripted(browser, urls, plan.steps)
            else:
                acts = act_with_model(browser, urls, plan.steps, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

        print("\n[4/4] Re-reading both consoles to check the end state")
        after = console_state(urls, cookies)
        for s in plan.steps:
            if s.outcome not in ("declined",):
                s.outcome = "done" if end_state(s, after) else ("not done" if s.outcome == "pending" else f"not done ({s.outcome})")
        _write(out, plan, readings, gate, after, [], args, run_id, readings.actions + acts)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    ok = all(s.outcome in ("done", "declined") for s in plan.steps)
    return 0 if ok else 1


def _write(out: Path, plan: Plan, r: Readings, gate: PlanGate, after: dict, problems: list[str], args, run_id: str, actions: int) -> None:
    lines = ["# Access provisioning run", "", f"Run {run_id} | Planner: {args.planner} | Approval: {args.approval} | Browser actions: {actions}", ""]
    if problems:
        lines += ["**Readings could not be verified against the pages. Nothing was changed.**", ""] + [f"- {p}" for p in problems]
    else:
        lines += ["| Step | Change | Why | Ticket | Approval | Result |", "|---|---|---|---|---|---|"]
        for s in plan.steps:
            appr = next((d["decision"] for d in gate.decisions if d["step"] == s.id), "not needed" if not s.needs_approval else "-")
            lines.append(f"| {s.id} | {s.describe()} | {s.why} | {s.ticket} | {appr} | {s.outcome} |")
        done = sum(s.outcome == "done" for s in plan.steps)
        lines += ["", f"Done and verified in the consoles: {done}/{len(plan.steps)}", ""]
        if plan.flags:
            lines += ["## For review (not changed)", ""] + [f"- **{f.kind.replace('_', ' ')}** {f.email}: {f.detail}" for f in plan.flags]
    if gate.refused:
        lines += ["", "## Refused by the plan gate", ""] + [f"- {w}" for w in gate.refused]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "plan.json").write_text(json.dumps({"steps": [s.__dict__ for s in plan.steps], "flags": [f.__dict__ for f in plan.flags],
                                               "approvals": gate.decisions, "refused": gate.refused}, indent=2))
    (out / "readings.json").write_text(json.dumps({"employees": r.employees, "events": r.events, "accounts": r.accounts}, indent=2))
    if after:
        (out / "console_state_after.json").write_text(json.dumps(after, indent=2))


if __name__ == "__main__":
    sys.exit(main())
