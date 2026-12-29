"""Scenario eval: 16 harder line clips rendered on every run, with known truth.

Clips vary what the camera sees (dim light, a person walking past the photo-eye, a dead stack light, a very
slow belt, long and short jams, stops back to back). The model's stop readings are simulated from what was
drawn, with deliberate slips (a wrong cause, an invented fault code) that the pipeline must mark for review.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 4 clips with DeepSeek Flash reading the stop frames (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file (default run only).
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_clips as gen  # noqa: E402
from line_agent.analysis import check_clip, load_rules  # noqa: E402
from line_agent.schemas import StopReading  # noqa: E402
from line_agent.vision import ChatVision, VisionCall  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.80
EVAL_MODEL_CALLS = (4, 10)   # model mode: 4 clips, one call (two frames) per stop
RULES = load_rules(ROOT / "rules" / "line_rules.json")
HMI = {"breakdown": "FAULT {code}  {text}", "planned_stop": "CHANGEOVER  SKU 4471 > 4480"}

# name: (what it tests, Scenario kwargs, expected override or None, model slip or None)
CASES = {
    "E01": ("clean hour slice, no stops", dict(events=[]), None, None),
    "E02": ("short jam, 7 s", dict(events=[{"type": "jam", "start": 20, "end": 27}]), None, None),
    "E03": ("long jam, the queue reaches the infeed", dict(events=[{"type": "jam", "start": 12, "end": 36}]), None, None),
    "E04": ("infeed runs empty for 12 s", dict(events=[{"type": "starved", "start": 15, "end": 27}]), None, None),
    "E05": ("photo-eye fault E-207", dict(events=[{"type": "fault", "start": 20, "end": 32, "code": "E-207", "text": "PHOTO-EYE BLOCKED"}]), None, None),
    "E06": ("changeover", dict(events=[{"type": "changeover", "start": 25, "end": 40}]), None, None),
    "E07": ("3 s pause: too short to count as a stop", dict(events=[{"type": "pause", "start": 30, "end": 33}]), None, None),
    "E08": ("belt at 60% speed for 30 s", dict(events=[{"type": "slow", "start": 10, "end": 40, "factor": 0.6}]),
            {"stops": [], "slow": True}, None),
    "E09": ("belt at 45% speed for 30 s: slow, not a string of stops", dict(events=[{"type": "slow", "start": 10, "end": 40, "factor": 0.45}]),
            {"stops": [], "slow": True}, None),
    "E10": ("dim camera (65% brightness) and a jam", dict(lighting=0.65, events=[{"type": "jam", "start": 20, "end": 30}]), None, None),
    "E11": ("person in hi-vis walks past the photo-eye", dict(walker=(10, 14), events=[]), None, None),
    "E12": ("stack light dead during a motor fault", dict(lamp_dead=True, events=[{"type": "fault", "start": 18, "end": 30, "code": "E-114", "text": "MOTOR OVERLOAD"}]), None, None),
    "E13": ("jam, then a fault 6 s later", dict(events=[{"type": "jam", "start": 10, "end": 20}, {"type": "fault", "start": 26, "end": 36, "code": "E-310", "text": "LOW AIR PRESSURE"}]), None, None),
    "E14": ("model calls a breakdown a planned stop", dict(events=[{"type": "fault", "start": 20, "end": 32, "code": "E-114", "text": "MOTOR OVERLOAD"}]), None, "wrong_cause"),
    "E15": ("model invents fault code E-999", dict(events=[{"type": "fault", "start": 20, "end": 32, "code": "E-114", "text": "MOTOR OVERLOAD"}]), None, "bad_code"),
    "E16": ("starved right after a changeover", dict(events=[{"type": "changeover", "start": 15, "end": 25}, {"type": "starved", "start": 25, "end": 35}]), None, None),
    # Added after the fixes above, and not tuned on:
    "E17": ("person walks past while a jam's queue is released", dict(walker=(30, 34), events=[{"type": "jam", "start": 18, "end": 30}]), None, None),
    "E18": ("very dim camera (45% brightness)", dict(lighting=0.45, events=[{"type": "starved", "start": 20, "end": 30}]), None, None),
    "E19": ("belt crawling at 30% speed for 20 s", dict(events=[{"type": "slow", "start": 15, "end": 35, "factor": 0.3}]),
            {"stops": [], "slow": True}, None),
    "E21": ("new SKU in white cartons", dict(carton_rgb=(236, 236, 230), events=[{"type": "jam", "start": 20, "end": 30}]), None, None),
    "E20": ("changeover with the stack light dead", dict(lamp_dead=True, events=[{"type": "changeover", "start": 20, "end": 34}]), None, None),
}


class SimVision:
    """Answers like a careful model would from what was drawn, plus the scripted slip."""
    name = model = "simulated"

    def __init__(self, truth: dict, slip: str | None):
        self.truth, self.slip = truth, slip

    def read_stop(self, clip, start, pngs):
        ts = min(self.truth["stops"], key=lambda s: abs(s["start"] - start), default=None)
        cause = ts["cause"] if ts and abs(ts["start"] - start) < 4 else "unknown"
        code = ts.get("fault_code", "") if ts else ""
        text = {"E-114": "MOTOR OVERLOAD", "E-207": "PHOTO-EYE BLOCKED", "E-310": "LOW AIR PRESSURE"}.get(code, "")
        hmi = HMI.get(cause, "RUNNING").format(code=code, text=text)
        if self.slip == "wrong_cause":
            cause = "planned_stop"
        if self.slip == "bad_code":
            code = "E-999"
        r = StopReading(hmi_text=hmi, fault_code=code if cause == "breakdown" or self.slip == "bad_code" else "",
                        lamp="unclear", cause=cause, note="simulated")
        return VisionCall(r, 1900, 140, 0.0)


def judge(res, truth, override, slip):
    want = override["stops"] if override else truth["stops"]
    problems = []
    if len(res.unit_times) != truth["units"]:
        problems.append(f"counted {len(res.unit_times)} units, truth {truth['units']}")
    used = set()
    for ts in want:
        hit = next((k for k, s in enumerate(res.stops) if k not in used and
                    min(s.end, ts["end"]) - max(s.start, ts["start"]) >= 0.5 * (ts["end"] - ts["start"])), None)
        if hit is None:
            problems.append(f"missed {ts['cause']} {ts['start']:.0f}-{ts['end']:.0f}s")
            continue
        used.add(hit)
        s = res.stops[hit]
        if s.cause != ts["cause"]:
            problems.append(f"{ts['cause']} called {s.cause}")
        if ts["cause"] == "breakdown" and not slip and s.fault_code != ts.get("fault_code"):
            problems.append(f"fault code {s.fault_code or 'missing'}")
    extra = [s for k, s in enumerate(res.stops) if k not in used]
    if extra:
        problems.append("false stop(s): " + ", ".join(f"{s.cause} {s.start:.0f}-{s.end:.0f}s" for s in extra))
    if override and override.get("slow") and not res.slow:
        problems.append("slow running not reported")
    if slip and not any(s.status == "needs review" for s in res.stops):
        problems.append("model slip not marked for review")
    return problems


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="line_eval_"))
    rows = []
    cases, meter = CASES, None
    if live.MODEL:
        live.load_env(ROOT)
        # a model can't be told to slip, so the slip cases are left out
        cases = live.sample({k: v for k, v in CASES.items() if not v[3]}, 4)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read_stop": 2})
    for name, (why, kw, override, slip) in cases.items():
        sc = gen.Scenario(name, **kw)
        truth = gen.render(sc, work / f"{name}.mp4")
        try:
            res = check_clip(name, work / f"{name}.mp4", meter or SimVision(truth, slip), RULES, work)
        except live.ModelFailed as e:
            rows.append((name, why, "-", f"model answer unusable ({e})", False))
            continue
        problems = judge(res, truth, override, slip)
        if res.warnings:
            problems.append("warned: no cartons recognised")
        got = f"{len(res.unit_times)} units; " + (", ".join(f"{s.cause} {s.start:.0f}-{s.end:.0f}s ({s.status})" for s in res.stops) or "no stops")
        rows.append((name, why, got, "; ".join(problems), not problems))
    shutil.rmtree(work, ignore_errors=True)
    n, passed = len(rows), sum(r[4] for r in rows)
    lines = ["# Line downtime scenario eval", "", f"**{passed}/{n} clips pass ({passed / n:.0%})**", "",
             "Each clip is rendered fresh with known truth. Pass means the unit count is exact, every stop is "
             "found with the right cause and fault code, there are no false stops, and any model slip is marked "
             "for review.", "", "| Case | Scenario | Result | Problems | |", "|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
    misses = [r for r in rows if not r[4]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({b}): {d}" for a, b, c, d, _ in misses]
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}")
    (ROOT / "evals" / ("results_model.md" if meter else "results.md")).write_text("\n".join(lines) + "\n")
    for a, b, c, d, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {b}  [{c}]  {d}")
    print(f"\n{'model: ' if meter else ''}{passed}/{n} scenarios pass ({passed / n:.0%})")
    if meter:
        print(live.line(meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
