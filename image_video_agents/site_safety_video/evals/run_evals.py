"""Scenario eval: 15 camera clips that are harder than the three samples, rendered on every run.

Crowds, near misses that last one frame or less than the sampling gap, people walking just outside the
lane, forklifts parked outside it, PPE lapses just under and over the 2-second rule, two people crossing
paths (can tracking keep them apart?), darker footage, and model slips such as a missed forklift or a
flickering hard-hat call. The model's readings are simulated from what was drawn plus the slips, so this
measures the sampling, zones, tracking, pixel check and debouncing.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 2 clips read by DeepSeek Flash, one frame a second (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import ImageEnhance

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_clips as gen  # noqa: E402
from ppe_agent.safety import CLEAR, COACHING, INCIDENT, check_clip, load_rules  # noqa: E402
from ppe_agent.vision import ChatVision, MockVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.80
EVAL_MODEL_CALLS = (40, 40)   # model mode, default sample


def P(path, vest=True, hat=True, frm=None, to=None):
    d = {"path": path, "vest": vest, "hat": hat}
    if frm is not None:
        d["from"], d["to"] = frm, to
    return d


LANE = 225  # y of the lane centre in pixels (lane is 191-259); feet sit 34 px below a person's y
FORK = {"path": [(0, 660, LANE), (20, 210, LANE)]}

# name: (people, forklift, darken, expected verdict, required incidents [(code, start_s)], why)
SCENARIOS = {
    "S01": ([P([(0, 300, 100), (20, 600, 110)]), P([(0, 620, 320), (20, 330, 330)]),
             P([(0, 100, 60), (20, 110, 300)]), P([(0, 450, 140), (20, 460, 130)])], FORK, 1.0,
            CLEAR, [], "four people in full PPE, forklift working the lane"),
    "S02": ([P([(0, 300, 150), (20, 600, 150)])], FORK, 1.0, CLEAR, [],
            "walks along the lane edge, feet just outside it"),
    "S03": ([P([(0, 400, LANE - 34), (20, 420, LANE - 34)])], {"path": [(0, 500, 90), (20, 520, 90)]}, 1.0,
            CLEAR, [], "stands in the lane while the forklift is parked outside it"),
    "S04": ([P([(6, 420, 150), (8, 430, 300)], frm=6, to=8)], FORK, 1.0, INCIDENT,
            [("PEDESTRIAN_IN_FORKLIFT_LANE", 7)], "crosses the lane in about a second"),
    "S05": ([P([(7.2, 420, 150), (7.8, 430, 300)], frm=7.2, to=7.8)], FORK, 1.0, INCIDENT,
            [("PEDESTRIAN_IN_FORKLIFT_LANE", 7)], "darts across between two sampled frames"),
    "S06": ([P([(5, 400, 320), (6.5, 380, 320)], vest=False, frm=5, to=6.5)], None, 1.0, CLEAR, [],
            "no vest for 1.5 s (under the 2 s rule)"),
    "S07": ([P([(5, 400, 320), (9, 360, 320)], vest=False, frm=5, to=9)], None, 1.0, COACHING,
            [("NO_HIVIS", 5)], "no vest for 4 s"),
    "S08": ([P([(0, 300, 320), (20, 600, 320)], vest=False), P([(0, 600, 330), (20, 300, 330)])], None, 1.0,
            COACHING, [("NO_HIVIS", 0)], "two people cross paths, one without a vest the whole clip"),
    "S09": ([P([(0, 300, 100), (20, 600, 110)]), P([(0, 620, 320), (20, 330, 330)])], FORK, 0.5, CLEAR, [],
            "footage at half brightness, everyone in PPE"),
    "S10": ([P([(0, 620, 320), (20, 330, 330)])], None, 0.5, CLEAR, [],
            "half brightness; model says 'no vest' for 3 s on someone wearing one"),
    "S11": ([P([(0, 90, 60), (20, 120, 300)], hat=False, frm=6, to=9)], None, 1.0, COACHING,
            [("NO_HARD_HAT", 6)], "no hard hat in racking for 3 s"),
    "S12": ([P([(0, 90, 60), (20, 120, 300)])], None, 1.0, CLEAR, [],
            "model's hard-hat call flickers on alternate frames"),
    "S13": ([P([(0, 300, 100), (20, 600, 110)]), P([(0, 100, 60), (20, 110, 300)], hat=False),
             P([(8, 420, 150), (12, 440, 310)], frm=8, to=12), P([(0, 620, 320), (20, 330, 330)]),
             P([(0, 500, 60), (20, 520, 70)])], FORK, 1.0, INCIDENT,
            [("PEDESTRIAN_IN_FORKLIFT_LANE", 8), ("NO_HARD_HAT", 0)], "five people, one near miss, one without a hat"),
    "S14": ([P([(7, 420, 160), (12, 440, 310)], frm=7, to=12)], FORK, 1.0, INCIDENT,
            [("PEDESTRIAN_IN_FORKLIFT_LANE", 8)], "model misses the forklift on one frame of the near miss"),
    "S15": ([P([(0, 400, LANE - 34), (20, 410, LANE - 34)])], {"path": [(10, 660, LANE), (20, 300, LANE)], "from": 10,
                                                               "to": 20}, 1.0, INCIDENT,
            [("PEDESTRIAN_IN_FORKLIFT_LANE", 10)], "standing in the lane when a forklift arrives at 10 s"),
}


def render(name, spec, darken, out_dir: Path) -> Path:
    gen.CLIPS[name] = {"people": spec[0], "forklift": spec[1]}
    tmp = Path(tempfile.mkdtemp())
    for i in range(gen.DUR * gen.FPS):
        im = gen.frame(name, i / gen.FPS)
        if darken != 1.0:
            im = ImageEnhance.Brightness(im).enhance(darken)
        im.save(tmp / f"f{i:04d}.png")
    out = out_dir / f"{name}.mp4"
    subprocess.run([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-framerate", str(gen.FPS), "-i",
                    str(tmp / "f%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22", str(out)], check=True)
    shutil.rmtree(tmp)
    return out


def readings(name):
    r = {str(s): gen.truth_at(name, float(s)) | {"usable": True} for s in range(gen.DUR)}
    if name == "S10":
        for s in (5, 6, 7):
            r[str(s)]["people"][0]["vest"] = False
    if name == "S12":
        for s in range(1, gen.DUR, 2):
            r[str(s)]["people"][0]["hard_hat"] = False
    if name == "S14":
        r["8"]["forklift"] = None
    return r


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="ppe_eval_"))
    rules = load_rules(ROOT / "rules" / "site_rules.json")
    cam = rules["cameras"]["dock_cam_A"]
    mock = {}
    clips = {}
    for name, spec in SCENARIOS.items():
        clips[name] = render(name, spec, spec[2], work)
        rules["cameras"][name] = cam
        mock[name] = readings(name)
    (work / "mock.json").write_text(json.dumps(mock))
    v = MockVision(work / "mock.json")
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        keep = set(live.spread([k for k in SCENARIOS if k not in ("S10", "S12", "S14")], 2))
        meter = v = live.Meter(ChatVision(live.provider(), live.model_name()), {"read_frame": 1})
    rows = []
    for name, spec in SCENARIOS.items():
        if meter is not None and name not in keep:
            continue
        exp, need, why = spec[3], spec[4], spec[5]
        try:
            res = check_clip(name, clips[name], v, rules, work / "frames")
        except live.ModelFailed as e:
            rows.append((name, why + " (model answer unusable)", exp, "FAILED", str(e)[:60], False))
            continue
        found = all(any(i.code == c and abs(i.start_s - s) <= 1 for i in res.incidents) for c, s in need)
        ok = res.verdict == exp and found
        got = "; ".join(f"{i.code} {i.start_s:.0f}-{i.end_s:.0f}s" for i in res.incidents) or "none"
        rows.append((name, why, exp, res.verdict, got, ok))
    n, passed = len(rows), sum(r[5] for r in rows)
    missed_near = [r for r in rows if r[2] == INCIDENT and r[3] != INCIDENT]
    lines = ["# Site safety scenario eval", "",
             f"**{passed}/{n} scenarios pass ({passed / n:.0%})** · near misses missed: {len(missed_near)}", "",
             "Clips are rendered fresh on each run at 5 fps and sampled once a second; the model's readings are "
             "simulated from what was drawn plus the slips named in the table.", "",
             "| Clip | Scenario | Expected | Got | Incidents | |", "|---|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {e} | {'✅' if ok else '❌'} |" for a, b, c, d, e, ok in rows]
    misses = [r for r in rows if not r[5]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({b}): got {d} ({e}), expected {c}" for a, b, c, d, e, _ in misses]
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)} · "
                        "only the sampled items are scored; failed answers count as misses")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
    for a, b, c, d, e, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {c:<9} {d:<9} {b}  [{e}]")
    print(f"\n{'model: ' if meter else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); near misses missed: {len(missed_near)}")
    if meter:
        print(live.line(meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
