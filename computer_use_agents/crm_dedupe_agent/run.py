"""CRM duplicate cleanup: find duplicate accounts by rules, merge them in the CRM's own screen, with approval.

Examples (run from computer_use_agents/):
    python -m crm_dedupe_agent.run                       # scripted; you approve each merge
    python -m crm_dedupe_agent.run --approval deny       # dry run: plan and screens, no merge
    python -m crm_dedupe_agent.run --planner deepseek --headed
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

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import COLS, act_scripted, act_with_model, read_scripted, read_with_model
from .apps.portals import COOKIE, LABELS, PASSWORD, USER, create_crm
from .dedupe import MERGE_FIELDS, Merge, Plan, make_plan

HERE = Path(__file__).parent


def _terminal_ask(q: str) -> bool:
    try:
        return input(q).strip().lower() in ("y", "yes")
    except EOFError:
        return False


class MergeGate:
    """A merge submit runs only if it is a planned merge with exactly the planned field choices, and a person
    approves it. Every other submit is refused (the read phase submits nothing)."""

    def __init__(self, merges: list[Merge], accounts: dict, *, mode: str, audit: AuditLog, ask: Callable[[str], bool] | None = None):
        self.merges, self.accounts, self.mode, self.audit, self.ask = merges, accounts, mode, audit, ask or _terminal_ask
        self.browser = None
        self.reading = True
        self.landed: Callable[[Merge], bool] | None = None  # set by main: does the CRM already show this merge?
        self.refused: list[str] = []
        self.decisions: list[dict] = []

    def __call__(self, context: BetaConfirmContext) -> bool:
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the buttons)")
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        form = self.browser.form_of(context.input.target)
        if form.get("method") != "post" or not form.get("is_submit"):
            return True
        f = form.get("fields", {})
        if self.reading:
            return self._refuse(f"submit {form.get('action')} during the read phase")
        choices = {k: f.get(f"f_{k}", "master") for k in MERGE_FIELDS}
        m = next((m for m in self.merges if (m.master, m.other) == (f.get("master"), f.get("other"))
                  and (m.outcome in ("pending", "retry") or (m.outcome == "submitted" and self.landed and not self.landed(m)))), None)
        if m is not None and m.outcome == "submitted":
            m.outcome = "retry"  # approved, but the click never landed (a notice over the page, an expired session)
        if m is None:
            return self._refuse(f"merge {f.get('other')} into {f.get('master')}: not a planned merge")
        if choices != m.choices:
            diff = ", ".join(f"{LABELS[k]} from {f.get('other') if v == 'other' else f.get('master')}" for k, v in choices.items() if v != m.choices[k])
            return self._refuse(f"{m.id} with different field choices ({diff})")
        if m.outcome == "retry":  # the same merge, already approved; it didn't land the first time
            ok, who = True, "earlier approval (redone: the first press didn't land)"
        else:
            ok, who = self._approve(m)
        self.decisions.append({"merge": m.id, "decision": "approved" if ok else "declined", "approver": who})
        self.audit.approval(context.member, m.describe(), "approved" if ok else "declined", who)
        m.outcome = "submitted" if ok else "declined"
        return ok

    def _approve(self, m: Merge) -> tuple[bool, str]:
        if self.mode != "ask":
            return self.mode == "approve", f"auto (--approval {self.mode})"
        a, b = self.accounts[m.master], self.accounts[m.other]
        rows = [f"  {LABELS[f]:<15} {a.get(f) or '(empty)':<34} {b.get(f) or '(empty)':<34} -> {m.result[f] or '(empty)'}" for f in MERGE_FIELDS]
        packet = "\n".join(["=" * 100, f"APPROVAL NEEDED: {m.describe()} (can't be undone)", f"Why: {m.reason}",
                            *([f"Owner conflict: {m.owner_conflict}"] if m.owner_conflict else []), "-" * 100,
                            f"  {'Field':<15} {m.master:<34} {m.other:<34} -> merged", *rows,
                            f"  Open deals: {a['open_opps']} + {b['open_opps']} move to {m.master}", ""])
        return self.ask(packet + "Approve? [y/N] "), "human (terminal)"

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (merge gate)")
        return False


def _login(crm: str):
    return httpx.post(f"{crm}/login", data={"username": USER, "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def crm_rows(crm: str, cookies) -> list[dict]:
    raw = httpx.get(f"{crm}/accounts", cookies=cookies).text
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", raw, re.S):
        cells = [html.unescape(c).strip() for c in re.findall(r"<td>([^<]*)</td>", tr)]
        if len(cells) >= 10:
            rows.append(dict(zip(COLS, cells[:10])))
    return rows


def check_readings(rows: list[dict], truth: list[dict]) -> list[str]:
    want = {r["id"]: r for r in truth}
    problems = [f"{r.get('id')}: not on the accounts page as recorded" for r in rows if want.get(r.get("id")) != r]
    if len({r.get("id") for r in rows}) != len(truth):
        problems.append(f"recorded {len(rows)} accounts, the page shows {len(truth)}")
    return problems


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    app = create_crm()

    with serve(app) as crm:
        cookies = _login(crm)
        jar = {"c": cookies}

        def renew() -> dict:  # sign in again when a page says the session expired; the model never holds the password
            jar["c"] = _login(crm)
            return {"name": COOKIE, "value": jar["c"].get(COOKIE), "url": crm}

        plan = Plan()
        gate = MergeGate(plan.merges, {}, mode=args.approval, audit=audit, ask=ask)
        with PlaywrightBrowser(allowed_origins=[crm], audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=[{"name": COOKIE, "value": cookies.get(COOKIE), "url": crm}],
                               url_policy=make_url_policy([crm]), confirm=gate, relogin={crm: renew}) as browser:
            gate.browser = browser
            print(f"\n[1/4] Reading the CRM's accounts with the {args.planner} planner")
            if args.planner == "scripted":
                rows, n1 = read_scripted(browser, crm)
            else:
                rows, n1 = read_with_model(browser, crm, planner=args.planner, model=args.model)
            before = crm_rows(crm, jar["c"])
            problems = check_readings(rows, before)
            for p in problems:
                print(f"  ! {p}")
            if problems:
                _write(out, Plan(), gate, rows, [], problems, args, run_id, n1)
                print(f"\nReadings could not be verified; nothing was merged. Report: {out / 'report.md'}")
                return 2
            built = make_plan(rows)
            plan.merges.extend(built.merges)
            plan.review.extend(built.review)
            gate.accounts = {r["id"]: r for r in rows}
            gate.landed = lambda m: m.other not in {r["id"] for r in crm_rows(crm, jar["c"])}
            print(f"\n[2/4] {len(rows)} accounts: {len(plan.merges)} merges planned, {len(plan.review)} look-alikes kept apart")
            for m in plan.merges:
                print(f"  {m.id} {m.describe()} ({m.reason}){'  owner conflict' if m.owner_conflict else ''}")
            print(f"\n[3/4] Merging (approval: {args.approval})")
            gate.reading = False
            if args.planner == "scripted":
                n2 = act_scripted(browser, crm, plan.merges)
            else:
                n2 = act_with_model(browser, crm, plan.merges, planner=args.planner, model=args.model)
        print("\n[4/4] Re-reading the CRM to check each merge")
        after = {r["id"]: r for r in crm_rows(crm, jar["c"])}
        for m in plan.merges:
            if m.outcome == "declined":
                continue
            landed = m.other not in after and m.master in after and all(after[m.master][f] == m.result[f] for f in MERGE_FIELDS)
            m.outcome = "done" if landed else f"not done ({m.outcome})"
        _write(out, plan, gate, rows, list(after.values()), [], args, run_id, n1 + n2)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    return 0 if all(m.outcome in ("done", "declined") for m in plan.merges) else 1


def _write(out, plan: Plan, gate: MergeGate, before, after, problems, args, run_id, actions) -> None:
    lines = ["# CRM duplicate cleanup", "", f"Run {run_id} | Planner: {args.planner} | Approval: {args.approval} | Browser actions: {actions}", ""]
    if problems:
        lines += ["**Readings could not be verified against the CRM. Nothing was merged.**", ""] + [f"- {p}" for p in problems]
    else:
        lines += [f"Accounts before: {len(before)} | after: {len(after)}", "",
                  "| Merge | Master | Merged away | Why | Fields taken from the duplicate | Approval | Result |", "|---|---|---|---|---|---|---|"]
        for m in plan.merges:
            took = ", ".join(f"{LABELS[f]} ({m.result[f]})" for f in MERGE_FIELDS if m.choices[f] == "other") or "none"
            appr = next((d["decision"] for d in gate.decisions if d["merge"] == m.id), "-")
            lines.append(f"| {m.id} | {m.master} | {m.other} | {m.reason} | {took} | {appr} | {m.outcome} |")
        conflicts = [m for m in plan.merges if m.owner_conflict]
        if conflicts:
            lines += ["", "## Owner handovers to confirm", ""] + [f"- {m.id} {m.master}: {m.owner_conflict}" for m in conflicts]
        if plan.review:
            lines += ["", "## Look-alikes kept apart", ""] + [f"- {r.a} / {r.b}: {r.detail}" for r in plan.review]
    if gate.refused:
        lines += ["", "## Refused by the merge gate", ""] + [f"- {w}" for w in gate.refused]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "plan.json").write_text(json.dumps({"merges": [m.__dict__ for m in plan.merges], "review": [r.__dict__ for r in plan.review],
                                               "approvals": gate.decisions, "refused": gate.refused}, indent=2))
    (out / "accounts_before.json").write_text(json.dumps(before, indent=2))
    if after:
        (out / "accounts_after.json").write_text(json.dumps(after, indent=2))


if __name__ == "__main__":
    sys.exit(main())
