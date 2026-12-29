"""Legacy desktop agent: register web-form insurance claims on a green-screen terminal, by screenshot and keyboard.

Examples (run from computer_use_agents/):
    python -m legacy_desktop_agent.run                        # offline: scripted keys, you approve each F10
    python -m legacy_desktop_agent.run --planner deepseek     # DeepSeek Flash reads screenshots (DEEPSEEK_API_KEY)
    python -m legacy_desktop_agent.run --planner openrouter
    python -m legacy_desktop_agent.run --approval approve     # no prompts (CI); decisions still logged
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from cua_kit import load_env
from cua_kit.audit import AuditLog

from .agent import Outcome, RegisterApproval, register_scripted, register_with_model
from .driver import TerminalComputer
from cua_kit.faults import faults_from_env

from .terminal.kestrel400 import Kestrel400

HERE = Path(__file__).parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queue", type=Path, default=HERE / "claims_queue.json")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")

    claims = json.loads(args.queue.read_text())
    out = args.out or HERE / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    # Failure runs: CUA_FAULTS='[{"kind": "session_drop", "after_claim": 1}]', or "busy" (times), "broadcast" (text), "tab_order".
    faults = {f.get("kind"): f for f in faults_from_env()}
    app = Kestrel400(drop_after_register=faults.get("session_drop", {}).get("after_claim", 0),
                     busy_f10=faults.get("busy", {}).get("times", 0), broadcast=faults.get("broadcast", {}).get("text", ""),
                     tab_order_changed="tab_order" in faults)
    if faults:
        from cua_kit import faults as F

        F.INJECTORS.append(app)  # the failure run reads app.fired to see which faults actually happened
    gate = RegisterApproval(app, mode=args.approval, audit=audit)
    outcomes: list[Outcome] = []
    print(f"\n[1/2] Registering {len(claims)} claims on KESTREL/400 ({args.planner} planner, approval: {args.approval})")
    with TerminalComputer(app, audit=audit, confirm=gate) as computer:
        for claim in claims:
            gate.claim = claim
            if args.planner == "scripted":
                o = register_scripted(computer, claim)
            else:
                o = register_with_model(computer, claim, planner=args.planner, model=args.model)
            outcomes.append(o)
            print(f"  {o.ref:<10} {o.status:<22} {o.claim_number or ''} {o.notes}")
            if o.evidence is not None:
                o.evidence.save(out / f"{o.ref}_screen.png")
        computer.save_gif(out / "session.gif")

    lines = [
        f"# Claims registration run, {datetime.now():%d %b %Y %H:%M}",
        "",
        f"Planner: {args.planner} | Approval: {args.approval} | Claims: {len(claims)} | "
        f"Registered: {sum(o.status == 'registered' for o in outcomes)}",
        "",
        "| Claim | Outcome | KESTREL/400 claim no. | Keys and clicks | Seconds | Notes |",
        "|---|---|---|---|---|---|",
    ] + [f"| {o.ref} | {o.status} | {o.claim_number or '-'} | {o.actions} | {o.seconds} | {o.notes} |" for o in outcomes]
    lines += ["", "## What the terminal holds now", "", "```json", json.dumps(app.claims, indent=2), "```"]
    if gate.decisions:
        lines += ["", "## Approvals", ""] + [f"- {d['claim']}: {d['decision']} by {d['approver']}" for d in gate.decisions]
    report = "\n".join(lines) + "\n"
    (out / "report.md").write_text(report)
    (out / "outcomes.json").write_text(json.dumps([o.as_dict() for o in outcomes], indent=2))
    (out / "claims_on_file.json").write_text(json.dumps(app.claims, indent=2))  # what the terminal now holds
    print(f"\n[2/2] Report: {out / 'report.md'}   Session recording: {out / 'session.gif'}\n\n{report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
