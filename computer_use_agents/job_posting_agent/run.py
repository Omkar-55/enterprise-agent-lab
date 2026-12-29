"""Job posting agent: post one approved job spec to two job boards' employer portals, with a person's yes per board.

Examples (run from computer_use_agents/):
    python -m job_posting_agent.run                       # scripted; you approve each publish
    python -m job_posting_agent.run --approval deny       # fill everything up to publish, publish nothing
    python -m job_posting_agent.run --planner deepseek --headed
    python -m job_posting_agent.run --spec my_job.yaml
"""

from __future__ import annotations

import argparse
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

from .agent import MY_JOBS, post_scripted, post_with_model
from .apps.portals import LOGINS, PASSWORD, create_hireloop, create_worknest
from .mapping import BoardPlan, diff, load_spec, plan, shown

HERE = Path(__file__).parent
BOARDS = {"worknest": "WorkNest", "hireloop": "HireLoop"}
PUBLISH = {"worknest": re.compile(r"^/jobs/[^/]+/publish$"), "hireloop": re.compile(r"^/post/publish$")}


def _terminal_ask(q: str) -> bool:
    try:
        return input(q).strip().lower() in ("y", "yes")
    except EOFError:
        return False


class PublishGate:
    """A job post is public, so publishing needs a person's yes, and is only offered when the board's own preview
    matches the spec field for field. Drafts and wizard steps are private and run on their own."""

    def __init__(self, plans: dict[str, BoardPlan], urls: dict[str, str], cookies: dict, *, mode: str, audit: AuditLog,
                 ask: Callable[[str], bool] | None = None):
        self.plans, self.cookies, self.mode, self.audit, self.ask = plans, cookies, mode, audit, ask or _terminal_ask
        self.board_of = {u: b for b, u in urls.items()}
        self.urls = urls
        self.browser = None
        self.refused: list[str] = []
        self.decisions: dict[str, dict] = {}

    def __call__(self, context: BetaConfirmContext) -> bool:
        url = context.tab_url or ""
        board = self.board_of.get(urlsplit(url)._replace(path="", query="", fragment="").geturl())
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the buttons)")
        if context.member not in ("left_click", "double_click") or self.browser is None or board is None:
            return True
        form = self.browser.form_of(context.input.target)
        if form.get("method") != "post" or not form.get("is_submit") or not PUBLISH[board].match(urlsplit(form["action"]).path):
            return True
        p = self.plans[board]
        if board in self.decisions and self.decisions[board]["decision"] == "approved" and not p.blocked:
            if self._live(board):
                return self._refuse(f"publish on {BOARDS[board]}: already live, publishing again would post it twice")
            who = "earlier approval (redone after the session expired)"  # approved, but the session ran out before it went live
            self.audit.approval(context.member, f"publish on {BOARDS[board]}", "approved", who)
            return True
        if p.blocked or board in self.decisions:
            return self._refuse(f"publish on {BOARDS[board]}: " + (p.blocked or "already decided"))
        preview = shown(httpx.get(url, cookies=self.cookies[board]).text)
        problems = diff(p.expected, preview)
        if problems:
            self.decisions[board] = {"decision": "refused", "why": problems}
            return self._refuse(f"publish on {BOARDS[board]}: the preview doesn't match the spec ({'; '.join(problems)})")
        ok, who = self._approve(board, p, preview)
        self.decisions[board] = {"decision": "approved" if ok else "declined", "approver": who}
        self.audit.approval(context.member, f"publish on {BOARDS[board]}", "approved" if ok else "declined", who)
        return ok

    def _live(self, board: str) -> bool:
        f = self.plans[board].form
        page = httpx.get(self.urls[board] + MY_JOBS[board], cookies=self.cookies[board], timeout=30).text
        return f"{f['title']} · {f['city']}" in page

    def _approve(self, board: str, p: BoardPlan, preview: dict) -> tuple[bool, str]:
        if self.mode != "ask":
            return self.mode == "approve", f"auto (--approval {self.mode})"
        rows = [f"  {k:<16} {(v[:90] + '...') if len(v) > 90 else v}" for k, v in preview.items()]
        packet = "\n".join(["=" * 80, f"APPROVAL NEEDED: publish this job on {BOARDS[board]} (public as soon as you say yes)",
                            "The board's preview matches the approved spec field for field:", "-" * 80, *rows,
                            *[f"  Note: {n}" for n in p.notes], ""])
        return self.ask(packet + "Publish? [y/N] "), "human (terminal)"

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (publish gate)")
        return False


def _login(board: str, base: str):
    return httpx.post(f"{base}/login", data={"username": LOGINS[board][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", type=Path, default=HERE / "job_spec.yaml")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    if not args.spec.exists():
        ap.error(f"no job spec at {args.spec}: give a YAML file with the same fields as {HERE.name}/job_spec.yaml")
    spec = load_spec(args.spec)
    plans = plan(spec)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"worknest": create_worknest(), "hireloop": create_hireloop()}

    print(f"\n[1/3] Mapped {spec['requisition']} \"{spec['title']}\" onto both boards")
    for b, p in plans.items():
        print(f"  {BOARDS[b]}: " + ("blocked: " + p.blocked if p.blocked else "ready") + "".join(f"\n    note: {n}" for n in p.notes))

    with serve(apps["worknest"]) as wn, serve(apps["hireloop"]) as hl:
        urls = {"worknest": wn, "hireloop": hl}
        cookies = {b: _login(b, u) for b, u in urls.items()}

        def renewer(b: str, u: str):
            def renew() -> dict:  # sign in again when a page says the session expired; the model never holds the password
                cookies[b] = _login(b, u)
                return {"name": LOGINS[b][0], "value": cookies[b].get(LOGINS[b][0]), "url": u}
            return renew

        gate = PublishGate(plans, urls, cookies, mode=args.approval, audit=audit, ask=ask)
        bc = [{"name": LOGINS[b][0], "value": cookies[b].get(LOGINS[b][0]), "url": u} for b, u in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               relogin={u: renewer(b, u) for b, u in urls.items()}) as browser:
            gate.browser = browser
            print(f"\n[2/3] Filling both boards with the {args.planner} planner (approval: {args.approval})")
            if args.planner == "scripted":
                outcome = post_scripted(browser, urls, plans)
            else:
                outcome = post_with_model(browser, urls, plans, planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")

        print("\n[3/3] Checking the live postings against the spec")
        live = {}
        counts = {b: len(a.state.published) for b, a in apps.items()}
        for b, a in apps.items():
            for jid in a.state.published:
                path = f"/p/{jid}" if b == "worknest" else f"/jobs/{jid}"
                page = shown(httpx.get(urls[b] + path).text)  # public page: no sign-in
                live[b] = {"id": jid, "url_path": path, "problems": diff(plans[b].expected, page)}
    _write(out, spec, plans, gate, outcome, live, args, run_id, counts)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    bad = any(n > 1 for n in counts.values()) or any(v["problems"] for v in live.values()) or any(b not in live for b, d in gate.decisions.items() if d["decision"] == "approved")
    unpublished_without_reason = [b for b in BOARDS if b not in gate.decisions and not plans[b].blocked]
    return 1 if bad or unpublished_without_reason else 0


def _write(out: Path, spec: dict, plans: dict, gate: PublishGate, outcome: dict, live: dict, args, run_id: str, counts: dict) -> None:
    lines = [f"# Job posting: {spec['requisition']} {spec['title']}", "",
             f"Run {run_id} | Planner: {args.planner} | Approval: {args.approval} | Browser actions: {outcome.get('actions', '-')}", "",
             "| Board | Preview vs spec | Publish | Live posting | Notes |", "|---|---|---|---|---|"]
    for b, p in plans.items():
        d = gate.decisions.get(b, {})
        check = "blocked: " + p.blocked if p.blocked else ("matches" if d.get("decision") in ("approved", "declined") else
                                                          "; ".join(d.get("why", [])) or outcome.get(b, "-"))
        lv = live.get(b)
        live_txt = "-" if not lv else (f"{lv['id']} matches the spec" if not lv["problems"] else "; ".join(lv["problems"]))
        lines.append(f"| {BOARDS[b]} | {check} | {d.get('decision', '-')} | {live_txt} | {'; '.join(p.notes) or '-'} |")
    if gate.refused:
        lines += ["", "## Refused by the publish gate", ""] + [f"- {w}" for w in gate.refused]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"plans": {b: p.__dict__ for b, p in plans.items()}, "decisions": gate.decisions,
                                                 "outcome": outcome, "live": live, "postings_per_board": counts, "refused": gate.refused}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
