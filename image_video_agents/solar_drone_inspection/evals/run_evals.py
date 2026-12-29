"""Scenario eval: thermal flights rendered fresh on each run, in two sets.

- dev: cases used while improving the pipeline.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.
  Its score is the honest estimate of how the pipeline does on flights it wasn't adjusted for.

The model's readings are simulated from what was drawn (the HUD numbers and each fault's true type), with
deliberate slips that must end up marked for review.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 3 flights per set with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_flights as gen  # noqa: E402
from pv_agent.inspect import inspect_flight, load_rules  # noqa: E402
from pv_agent.schemas import AnomalyReading, HudReading  # noqa: E402
from pv_agent.vision import Call  # noqa: E402
from pv_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.75, "held_out": 0.50}
EVAL_MODEL_CALLS = (8, 16)   # model mode, default sample
RULES = load_rules(ROOT / "rules" / "inspection_rules.json")
N = 16  # panels per row keeps each flight short


def F(name, **kw):
    kw.setdefault("panels", N)
    return gen.Flight(name, **kw)


HC, DI, OFF = "hot_cell", "diode", "offline"
CASES = {
    "dev": {
        "D01": ("clean block, no faults", F("D01")),
        "D02": ("hot cell just over the threshold (+9 °C)", F("D02", faults=[{"panel": "A06", "type": HC, "dt": 9}])),
        "D03": ("weak bypass diode (+5 °C)", F("D03", faults=[{"panel": "B09", "type": DI, "dt": 5, "third": 1}])),
        "D04": ("string of three panels offline", F("D04", faults=[{"panel": p, "type": OFF, "dt": 6} for p in ("B04", "B05", "B06")])),
        "D05": ("large glare for the whole flight", F("D05", glare=(0, 99, 480, 250, 40), faults=[{"panel": "A10", "type": HC, "dt": 15}])),
        "D06": ("fast, uneven drone speed", F("D06", speed=320, speed_jitter=0.3, faults=[{"panel": "A04", "type": DI, "dt": 9, "third": 0}])),
        "D07": ("cloud shadow over a hot cell", F("D07", cloud=(900, 1700, 6), faults=[{"panel": "B07", "type": HC, "dt": 14}])),
        "D08": ("low irradiance (580 W/m²)", F("D08", irradiance=580, faults=[{"panel": "A12", "type": HC, "dt": 16}])),
        "D09": ("model calls a hot cell a reflection", F("D09", faults=[{"panel": "A08", "type": HC, "dt": 18}]), "reflection"),
    },
    "held_out": {
        "H01": ("hot cell in a corner cell", F("H01", faults=[{"panel": "B11", "type": HC, "dt": 25, "cell": (0, 0)}])),
        "H02": ("two hot cells side by side and a diode", F("H02", faults=[{"panel": "A05", "type": HC, "dt": 12}, {"panel": "A06", "type": HC, "dt": 11, "cell": (4, 8)},
                                                                            {"panel": "B13", "type": DI, "dt": 7, "third": 2}])),
        "H03": ("strong sway and uneven speed", F("H03", wobble_px=25, speed_jitter=0.25, faults=[{"panel": "B02", "type": HC, "dt": 13}])),
        "H04": ("offline panel at the start of a row", F("H04", faults=[{"panel": "A01", "type": OFF, "dt": 6}])),
        "H05": ("glare sits where a hot cell passes", F("H05", glare=(0, 99, 300, 120, 30), faults=[{"panel": "A09", "type": HC, "dt": 14}])),
        "H06": ("hot day, panels at 48 °C", F("H06", ambient_panel=48, faults=[{"panel": "B08", "type": HC, "dt": 12}])),
        "H07": ("cloud edge cuts through a panel", F("H07", cloud=(1180, 1900, 6), faults=[{"panel": "A14", "type": HC, "dt": 15}])),
        "H08": ("two offline panels that aren't neighbours", F("H08", faults=[{"panel": "A05", "type": OFF, "dt": 6}, {"panel": "A07", "type": OFF, "dt": 6}])),
    },
}


def expected(faults):
    """[(kind, first panel, members)] with neighbouring offline panels grouped into one string."""
    out = []
    off = sorted((f["panel"] for f in faults if f["type"] == OFF), key=lambda p: (p[0], int(p[1:])))
    run: list[str] = []
    for p in off + [None]:
        if p and run and p[0] == run[-1][0] and int(p[1:]) == int(run[-1][1:]) + 1:
            run.append(p)
            continue
        if run:
            out.append(("string_offline" if len(run) > 1 else "panel_offline", run[0], run))
        run = [p] if p else []
    for f in faults:
        if f["type"] != OFF:
            out.append(({"diode": "bypass_diode"}.get(f["type"], f["type"]), f["panel"], [f["panel"]]))
    return out


class SimVision:
    name = model = "simulated"

    def __init__(self, flight, slip=None):
        self.f, self.slip = flight, slip
        self.kinds = {m: k for k, _, ms in expected(flight.faults) for m in ms}

    def read_hud(self, flight, png):
        return Call(HudReading(irradiance_w_m2=self.f.irradiance, wind_m_s=3, height_m=30, scale_min_c=15, scale_max_c=75))

    def read_anomaly(self, flight, pid, png):
        kind = self.slip or self.kinds.get(pid, "none")
        return Call(AnomalyReading(kind=kind, note="simulated"))


def judge(res, flight, slip):
    problems = []
    if len(res.panels) != 2 * flight.panels:
        problems.append(f"found {len(res.panels)} panels, expected {2 * flight.panels}")
    got = {a.pid: a for a in res.anomalies}
    want = expected(flight.faults)
    for kind, pid, members in want:
        a = got.get(pid)
        if not a:
            problems.append(f"missed {kind} on {pid}")
        elif a.kind != kind:
            problems.append(f"{pid} {kind} called {a.kind}")
    extra = set(got) - {pid for _, pid, _ in want}
    if extra:
        problems.append("false alarm: " + ", ".join(f"{p} {got[p].kind}" for p in sorted(extra)))
    should_be_valid = flight.irradiance >= RULES["min_irradiance_w_m2"]
    if res.valid != should_be_valid:
        problems.append("validity wrong")
    if slip and not any(a.status == "needs review" for a in res.anomalies):
        problems.append("model slip not marked for review")
    return problems


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="pv_eval_"))
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read_hud": 1, "read_anomaly": 1})
    for s in sets:
        rows = []
        for name, (why, flight, *slip) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and (len(v) > 2))}, 3).items():
            slip = slip[0] if slip else None
            gen.render(flight, work / f"{name}.mp4")
            try:
                res = inspect_flight(name, work / f"{name}.mp4", meter or SimVision(flight, slip), RULES, work)
            except live.ModelFailed as e:
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            problems = judge(res, flight, slip)
            got = ", ".join(f"{a.pid} {a.kind} ({a.status})" for a in res.anomalies) or "no findings"
            rows.append((name, why, got + ("" if res.valid else "; provisional"), "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{got}]  {'; '.join(problems)}")
        table[s] = rows
        rate = sum(r[4] for r in rows) / len(rows)
        fails |= rate < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# Solar drone inspection scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means every panel is found, every fault is found with the right type, there are no false "
              "alarms, low-irradiance flights are marked provisional, and model slips go to review. The held-out set "
              "was written and committed with the dev set before any tuning and is never used to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Result | Problems | |", "|---|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
        lines.append("")
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}  ")
    (ROOT / "evals" / ("results_model.md" if meter else "results.md")).write_text("\n".join(lines))
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        print(f"{'model ' if meter else ''}{s}: {p}/{len(rows)} scenarios pass ({p / len(rows):.0%})")
    if meter:
        print(live.line(meter))
        return 0
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
