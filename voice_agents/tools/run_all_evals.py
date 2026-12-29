"""Run every voice demo's evals in one go, with the offline rules, a live model, or both side by side.

    python tools/run_all_evals.py                 # offline rules, no key needed
    python tools/run_all_evals.py --mode llm      # the LLM brain in every demo (uses API credits)
    python tools/run_all_evals.py --mode both     # rules, then the model, and a comparison table
    python tools/run_all_evals.py --only order_support_voice_desk lpg_refill_hinglish_line

Exit code: 0 when every runner finished (failed checks are reported, not fatal), 2 when any runner crashed, timed out
or couldn't start, 1 when --mode llm has no key. Demo folders with evals that aren't listed below are reported as skipped.

For --mode llm, put OPENROUTER_API_KEY (or DEEPSEEK_API_KEY) in voice_agents/.env or your shell; it is
passed to every demo, and LLM_MODEL there picks the model for all of them. Results go to
tools/results/summary_<mode>.json and a markdown table to tools/results/summary.md.

Each demo still has its own runner; this script only calls them and collects their summary lines.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

VOICE = Path(__file__).resolve().parents[1]
OUT = VOICE / "tools" / "results"

# demo -> list of (label, command for rules, command for llm or None when the check has no LLM side)
DEMOS: dict[str, list[tuple[str, list[str], list[str] | None]]] = {
    "order_support_voice_desk": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "payment_reminder_outbound_call": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "lpg_refill_hinglish_line": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"]),
                                 ("language layer", ["evals/run_nlu.py"], None)],
    "live_agent_assist": [("replays", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "warehouse_floor_voice_assistant": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "conversational_ivr_router": [("routing", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "retailer_voice_ordering": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "vehicle_service_booking": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "hotel_guest_services": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "candidate_phone_screen": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "post_call_survey_agent": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "motor_claim_intake": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "it_helpdesk_voice_line": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "clinic_appointment_line": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "courier_pickup_line": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "card_block_helpline": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "incident_bridge_scribe": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "shift_fill_caller": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "discovery_interviewer": [("interviews", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "warm_handover_desk": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "sales_call_logger": [("debriefs", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "call_quality_scorer": [("judge vs human QA", ["calibrate.py", "--judge", "heuristic"], ["calibrate.py", "--judge", "llm"])],
}

# Lines worth keeping from each runner's output: pass counts, accuracy, recall, agreement.
_KEEP = re.compile(r"(\d+/\d+ (replays |call flows )?passed|accuracy \d+%|prompt recall|^\s*(dev|holdout)\s+\d+/\d+|kappa|^\w+\s+\d+%\s+\d+%)", re.I)
_SCORE = re.compile(r"(\d+)/(\d+)")


def load_env() -> dict:
    env = dict(os.environ)
    f = VOICE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def run_one(demo: str, args: list[str], env: dict, timeout: int) -> dict:
    t0 = time.time()
    crashed = None
    try:
        p = subprocess.run([sys.executable, *args], cwd=VOICE / demo, env=env, capture_output=True, text=True, timeout=timeout)
        out, code = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired:
        out, code, crashed = "timed out", -1, f"timed out after {timeout} s"
    except OSError as e:
        out, code, crashed = str(e), -1, f"could not start: {e}"
    if crashed is None and "Traceback (most recent call last)" in out:
        last = [ln for ln in out.strip().splitlines() if ln.strip()][-1]
        crashed = last[:300]
    lines = [ln.strip() for ln in out.splitlines() if _KEEP.search(ln)]
    scripted, held, held_v2, extra = [0, 0], [0, 0], [0, 0], []
    for ln in lines:
        low, m = ln.lower(), _SCORE.search(ln)
        if re.search(r"accuracy (\d+)%", low):
            extra.append("held-out accuracy " + re.search(r"accuracy (\d+)%", low).group(1) + "%")
        elif re.match(r"(dev|holdout)\s", low) and m:
            extra.append(("phrases dev " if low.startswith("dev") else "phrases held-out ") + m.group(0))
        elif "kappa" in low or re.match(r"\w+\s+\d+%", low) or "no longer a clean test" in low:
            continue
        elif m and "passed" in low:
            bucket = held_v2 if "v2" in low else held if ("holdout" in low or "held-out" in low) else scripted
            bucket[0] += int(m.group(1))
            bucket[1] += int(m.group(2))
            if "recall" in low and bucket is held:
                extra.append("held-out prompt recall " + re.search(r"recall (\d+)%", low).group(1) + "%")
    kappas = [float(x) for x in re.findall(r"\s(-?\d\.\d+|1\.0|0)\s*$", "\n".join(out.splitlines()), re.M)] if "kappa" in out else []
    if kappas:
        extra.append(f"agreement with human QA, mean kappa {sum(kappas) / len(kappas):.2f}")
    return {"demo": demo, "command": " ".join(args), "exit": code, "seconds": round(time.time() - t0, 1), "summary": lines,
            "scripted": scripted, "held_out": held, "held_out_v2": held_v2, "notes": extra,
            "passed": scripted[0] + held[0] + held_v2[0], "total": scripted[1] + held[1] + held_v2[1],
            "crashed": crashed,
            "error": [crashed] if crashed else (None if lines or code == 0 else out.strip().splitlines()[-1:] or ["no output"])}


def run(mode: str, only: list[str] | None, timeout: int) -> list[dict]:
    env = load_env()
    if mode == "llm":
        if not (env.get("OPENROUTER_API_KEY") or env.get("DEEPSEEK_API_KEY")):
            sys.exit("No OPENROUTER_API_KEY or DEEPSEEK_API_KEY found in the shell or voice_agents/.env; the LLM runs need one.")
        env["AGENT_MODE"] = "llm"
    else:
        env["AGENT_MODE"] = "mock"
    rows = []
    for demo, checks in DEMOS.items():
        if only and demo not in only:
            continue
        for label, rules_cmd, llm_cmd in checks:
            cmd = rules_cmd if mode == "mock" else llm_cmd
            if cmd is None:
                continue
            print(f"[{mode}] {demo} · {label} …", flush=True)
            r = run_one(demo, cmd, env, timeout)
            r["check"] = label
            for ln in r["summary"]:
                print("     " + ln)
            if r["error"]:
                print("     error: " + " ".join(r["error"]))
            rows.append(r)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"summary_{mode}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    return rows


def _cell(r: dict | None) -> str:
    if r is None:
        return "n/a"
    if r["error"] and not r["summary"]:
        return "error"
    parts = []
    if r["scripted"][1]:
        parts.append(f"scripted {r['scripted'][0]}/{r['scripted'][1]}")
    if r["held_out"][1]:
        parts.append(f"held-out {r['held_out'][0]}/{r['held_out'][1]}")
    if r.get("held_out_v2", [0, 0])[1]:
        parts.append(f"fresh held-out {r['held_out_v2'][0]}/{r['held_out_v2'][1]}")
    return " · ".join(parts + r["notes"]) or "ran"


def table(results: dict[str, list[dict]]) -> str:
    modes = list(results)
    head = "| Demo | Check | " + " | ".join("Offline rules" if m == "mock" else "LLM" for m in modes) + " |"
    lines = [head, "|" + "---|" * (2 + len(modes))]
    keys = []
    for m in modes:
        for r in results[m]:
            if (r["demo"], r["check"]) not in keys:
                keys.append((r["demo"], r["check"]))
    for demo, check in keys:
        cells = [_cell(next((x for x in results[m] if x["demo"] == demo and x["check"] == check), None)) for m in modes]
        lines.append(f"| {demo} | {check} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def check_coverage() -> list[str]:
    """Every demo folder with an evals/ runner should be in DEMOS, so --mode llm covers all of them."""
    found = sorted(d.name for d in VOICE.iterdir() if d.is_dir() and ((d / "evals").is_dir() or (d / "calibrate.py").exists()))
    return [d for d in found if d not in DEMOS]


def main() -> None:
    missing = check_coverage()
    if missing:
        print("warning: demos with evals not listed in DEMOS, so they are skipped: " + ", ".join(missing), file=sys.stderr)
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="mock", choices=["mock", "llm", "both"])
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--timeout", type=int, default=1800, help="seconds per demo")
    a = ap.parse_args()
    modes = ["mock", "llm"] if a.mode == "both" else [a.mode]
    results: dict[str, list[dict]] = {}
    try:
        for m in modes:
            results[m] = run(m, a.only, a.timeout)
    except KeyboardInterrupt:
        print("\nInterrupted; writing what finished.", file=sys.stderr)
    if not results:
        sys.exit(130)
    md = table(results)
    (OUT / "summary.md").write_text(md + "\n\nScripted = core and hard calls, fixed until they passed. Held-out = written after each demo was finished, never tuned on.\n")
    print("\n" + md)
    print(f"\nSaved to {OUT.relative_to(VOICE)}/")
    crashed = [f"{r['demo']} ({m}): {r['crashed']}" for m, rows in results.items() for r in rows if r.get("crashed")]
    if crashed:
        print("\nThese runs crashed or timed out (failed checks are not counted here):\n  " + "\n  ".join(crashed), file=sys.stderr)
        sys.exit(2)    # 0 = every runner finished (checks may still fail); 2 = a runner crashed, timed out or couldn't start


if __name__ == "__main__":
    main()
