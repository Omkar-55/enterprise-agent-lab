"""QA regression agent: run a plain-English checklist against a release candidate, file what broke.

Examples (run from computer_use_agents/):
    python -m qa_regression_agent.run                          # offline: scripted checks on 2.4.1-rc, you approve each bug
    python -m qa_regression_agent.run --release 2.4.0          # the current build: everything should pass
    python -m qa_regression_agent.run --planner deepseek       # DeepSeek reads the plain-English steps (DEEPSEEK_API_KEY)
    python -m qa_regression_agent.run --planner openrouter --headed
    python -m qa_regression_agent.run --no-file                # test only, draft bug reports, file nothing
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.approval import ApprovalGate
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import CheckResult, run_check
from .apps.shop import create_app as create_shop
from .apps.tracker import create_app as create_tracker
from .filing import Filed, bug_body, bug_title, file_bugs, review_packet

HERE = Path(__file__).parent
NEVER = re.compile(r"(?!x)x")


class QaGuard:
    """Confirm hook for a QA run.

    - On the application under test, a tester never commits a customer transaction: any click on a
      'confirm / submit / pay / place order' control there is refused outright.
    - In the tracker, 'Create issue' goes to the approval gate (ask / approve / deny).
    """

    COMMIT = re.compile(r"\b(confirm|submit|pay|place order|delete|cancel order)\b", re.IGNORECASE)

    def __init__(self, gate: ApprovalGate, app_origin: str, audit: AuditLog) -> None:
        self.gate, self.app_origin, self.audit = gate, app_origin, audit
        self.browser = None
        self.refused: list[str] = []

    def __call__(self, context: BetaConfirmContext) -> bool:
        if (context.tab_url or "").startswith(self.app_origin) and context.member in ("left_click", "double_click"):
            el = self.browser.element_summary(context.input.target)
            label = el.get("label") or el.get("text") or ""
            if el.get("action") == "confirm-return" or self.COMMIT.search(label):
                self.refused.append(label)
                self.audit.approval(context.member, f'click "{label}" on the app under test', "refused", "policy (QA never commits transactions)")
                return False
        return self.gate(context)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default="2.4.1-rc", choices=["2.4.0", "2.4.1-rc"])
    ap.add_argument("--checklist", type=Path, default=HERE / "checklist.yaml")
    ap.add_argument("--only", nargs="*", help="check IDs to run (default: all)")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask", help="for filing bugs")
    ap.add_argument("--no-file", action="store_true", help="draft bug reports but don't open the tracker")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    suite = yaml.safe_load(args.checklist.read_text())
    checks = [c for c in suite["checks"] if not args.only or c["id"] in args.only]
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")

    results: list[CheckResult] = []
    filed: list[Filed] = []
    with serve(create_shop(args.release)) as shop, serve(create_tracker()) as tracker:
        gate = ApprovalGate(mode=args.approval, audit=audit, consequential_actions={"file-bug"},
                            label_pattern=NEVER, screenshot_dir=out / "evidence")
        guard = QaGuard(gate, shop, audit)
        with PlaywrightBrowser(
            allowed_origins=[shop, tracker],
            audit=audit,
            headless=not args.headed,
            executable_path=default_executable(),
            slow_mo_ms=args.slow_mo,
            url_policy=make_url_policy([shop, tracker]),
            confirm=guard,
        ) as browser:
            gate.browser = guard.browser = browser
            print(f"\n[1/3] Running {len(checks)} checks on ShopTrack {args.release} ({args.planner} planner)")
            for check in checks:
                r = run_check(browser, shop, check, suite, planner=args.planner, evidence_dir=out / "evidence", model=args.model)
                results.append(r)
                mark = {"pass": "PASS", "fail": "FAIL", "blocked": "BLOCKED"}[r.status]
                print(f"  {mark:<8}{r.id:<11}{r.title}")
                if r.status != "pass":
                    print(f"          {r.observed[:160]}")

            failures = [r for r in results if r.status == "fail"]
            if failures and not args.no_file:
                print(f"\n[2/3] Filing {len(failures)} bugs in the tracker (approval: {args.approval})")
                gate.review = review_packet({})
                filed = file_bugs(browser, tracker, failures, args.release, run_id)
                for f in filed:
                    print(f"  {f.check_id:<11}{f.status:<10}{f.issue_id or ''} {f.note}")
            else:
                print("\n[2/3] Nothing to file" if not failures else "\n[2/3] --no-file: bug drafts only")

    drafts = out / "bug_drafts"
    drafts.mkdir(exist_ok=True)
    for r in failures:
        (drafts / f"{r.id}.md").write_text(f"# {bug_title(r, args.release)}\n\nPriority: {r.priority}\n\n{bug_body(r, args.release, run_id)}")
    report = _report(results, filed, guard.refused, args, run_id)
    (out / "report.md").write_text(report)
    (out / "results.json").write_text(json.dumps([r.as_dict() for r in results], indent=2))
    print(f"\n[3/3] Report: {out / 'report.md'}\n" + report)
    return 0


def _report(results: list[CheckResult], filed: list[Filed], refused: list[str], args, run_id: str) -> str:
    n = len(results)
    passed = sum(r.status == "pass" for r in results)
    lines = [
        f"# Regression run {run_id}: ShopTrack {args.release}",
        "",
        f"Planner: {args.planner} | Checks: {n} | Passed: {passed} | Failed: {sum(r.status == 'fail' for r in results)} | "
        f"Blocked: {sum(r.status == 'blocked' for r in results)}",
        "",
        "**Release gate: " + ("GO" if passed == n else "NO-GO") + "**",
        "",
        "| Check | Priority | Result | Observed | Actions | Seconds |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        observed = r.observed.replace("|", "/")[:120] if r.status != "pass" else ""
        lines.append(f"| {r.id} {r.title} | {r.priority} | {r.status} | {observed} | {r.actions} | {r.seconds} |")
    if filed:
        lines += ["", "## Bugs", "", "| Check | Outcome | Issue | Note |", "|---|---|---|---|"]
        for f in filed:
            lines.append(f"| {f.check_id} | {f.status} | {f.issue_id or '-'} | {f.note} |")
    if refused:
        lines += ["", f"Refused by policy (QA never commits transactions): {', '.join(refused)}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
