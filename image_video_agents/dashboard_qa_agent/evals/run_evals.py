"""Scenario eval: 34 dashboard screenshots that are harder than the six samples, generated on every run.

Different figures every time, screenshots scaled down and up, heavy JPEG compression, small KPI drifts
that are inside and outside tolerance, a typed-over label on each bar (subtle and obvious), axes cut
at different heights, each region missing in turn, a stale refresh, a format bug, and model slips.
The model's reading is simulated from what was drawn (plus the slips), so this measures the checks.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 4 screenshots read by DeepSeek Flash instead of simulated (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import csv
import io
import json
import random
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_dashboards as gen  # noqa: E402
from dash_agent.qa import BLOCK, FIX, SEND, Dashboard, check, load_rules, load_source  # noqa: E402
from dash_agent.pixels import bar_heights  # noqa: E402
from dash_agent.schemas import DashboardReading  # noqa: E402
from dash_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.85
EVAL_MODEL_CALLS = (4, 4)   # model mode, default sample
PERIOD, OLD = "15-21 Dec 2026", "8-14 Dec 2026"
REGIONS = ["North", "South", "East", "West"]


def data(seed):
    r = random.Random(seed)
    return {k: (round(r.uniform(0.6, 1.55), 2), r.randint(9000, 19000), 0) for k in REGIONS}


def with_returns(d, seed):
    r = random.Random(seed + 1)
    return {k: (v[0], v[1], int(v[1] * r.uniform(0.04, 0.08))) for k, v in d.items()}


def reading(period, kpis, bars, ymin=0.0, ymax=1.6, refreshed="Data refreshed 22 Dec 2026, 06:00"):
    return {"readable": True, "title": "Northwind Retail · Weekly sales", "period_text": period,
            "refreshed_text": refreshed, "kpis": [{"name": n, "value_text": v} for n, v in kpis],
            "charts": [{"title": "Revenue by region (₹ Cr)", "y_axis_min": ymin, "y_axis_max": ymax,
                        "bars": [{"label": k, "value_text": f"{v:.2f}"} for k, v in bars.items()]}],
            "confidence": 0.9}


def write_csv(path, d):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["region", "revenue_cr", "orders", "returns"])
        for k, (rev, o, ret) in d.items():
            w.writerow([k, rev, o, ret])


def build(work: Path):
    cases = []  # (id, group, why, expected, image_path, reading, source_csv, previous_csv)

    def case(cid, group, why, exp, img, rd, src, prev, post=None, jpeg=None):
        p = work / f"{cid}.png"
        if post:
            img = post(img)
        if jpeg:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=jpeg)
            img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
        img.save(p)
        cases.append((cid, group, why, exp, p, rd, src, prev))

    for k in range(14):
        seed = 1000 + k
        this, last = with_returns(data(seed), seed), with_returns(data(seed + 500), seed + 500)
        src, prev = work / f"src_{k}.csv", work / f"prev_{k}.csv"
        write_csv(src, this)
        write_csv(prev, last)
        t = gen.totals(this)
        bars = {r: v[0] for r, v in this.items()}
        kp = gen.kpis(*t)
        base = lambda **kw: gen.dashboard(PERIOD, kp, bars, **kw)  # noqa: E731

        if k == 0:
            case("D-00", "clean", "clean, new figures", SEND, base(), reading(PERIOD, kp, bars), src, prev)
            case("D-01", "clean", "screenshot scaled to 60%", SEND, base(), reading(PERIOD, kp, bars), src, prev,
                 post=lambda im: im.resize((int(im.width * 0.6), int(im.height * 0.6))))
            case("D-02", "clean", "screenshot scaled to 150%", SEND, base(), reading(PERIOD, kp, bars), src, prev,
                 post=lambda im: im.resize((int(im.width * 1.5), int(im.height * 1.5))))
            case("D-03", "clean", "JPEG quality 35", SEND, base(), reading(PERIOD, kp, bars), src, prev, jpeg=35)
        if k == 1:
            drift = gen.kpis(t[0] * 1.003, t[1], t[2])
            case("D-10", "tolerance", "revenue tile 0.3% off (rounding)", SEND,
                 gen.dashboard(PERIOD, drift, bars), reading(PERIOD, drift, bars), src, prev)
            off = gen.kpis(t[0] * 1.02, t[1], t[2])
            case("D-11", "tolerance", "revenue tile 2% off", BLOCK, gen.dashboard(PERIOD, off, bars),
                 reading(PERIOD, off, bars), src, prev)
            o2 = gen.kpis(t[0], t[1] + 900, t[2])
            case("D-12", "tolerance", "orders tile 900 off", BLOCK, gen.dashboard(PERIOD, o2, bars),
                 reading(PERIOD, o2, bars), src, prev)
        if k == 2:
            for i, r in enumerate(REGIONS):
                wrong = {r: round(bars[r] * 0.6, 2)}
                case(f"D-2{i}", "typed-over label", f"{r} bar drawn 40% short", BLOCK,
                     gen.dashboard(PERIOD, kp, bars, draw_value=wrong), reading(PERIOD, kp, bars), src, prev)
        if k == 3:
            for i, r in enumerate(["North", "West"]):
                wrong = {r: round(bars[r] * 0.88, 2)}
                case(f"D-3{i}", "typed-over label", f"{r} bar drawn 12% short", BLOCK,
                     gen.dashboard(PERIOD, kp, bars, draw_value=wrong), reading(PERIOD, kp, bars), src, prev)
            wrong = {"South": round(bars["South"] * 0.95, 2)}
            case("D-32", "typed-over label", "South bar drawn 5% short (below the 8% tolerance)", BLOCK,
                 gen.dashboard(PERIOD, kp, bars, draw_value=wrong), reading(PERIOD, kp, bars), src, prev)
        if k == 4:
            for i, lo in enumerate([0.2, 0.4, 0.6]):
                hi = 1.6
                case(f"D-4{i}", "truncated axis", f"axis starts at {lo}", FIX,
                     gen.dashboard(PERIOD, kp, bars, y_min=lo, y_max=hi), reading(PERIOD, kp, bars, ymin=lo), src, prev)
        if k == 5:
            for i, miss in enumerate(REGIONS):
                keep = [r for r in REGIONS if r != miss]
                kk = gen.kpis(*gen.totals(this, keep))
                b2 = {r: bars[r] for r in keep}
                case(f"D-5{i}", "filter left on", f"{miss} filtered out", BLOCK, gen.dashboard(PERIOD, kk, b2),
                     reading(PERIOD, kk, b2), src, prev)
        if k == 6:
            lt = gen.totals(last)
            lk, lb = gen.kpis(*lt), {r: v[0] for r, v in last.items()}
            case("D-60", "stale refresh", "last week's data and period", BLOCK,
                 gen.dashboard(OLD, lk, lb, footer="Data refreshed 15 Dec 2026, 06:00"),
                 reading(OLD, lk, lb, refreshed="Data refreshed 15 Dec 2026, 06:00"), src, prev)
            case("D-61", "stale refresh", "new period label, last week's numbers", BLOCK,
                 gen.dashboard(PERIOD, lk, lb), reading(PERIOD, lk, lb), src, prev)
        if k == 7:
            fk = gen.kpis(t[0], t[1], t[2] / 10)
            case("D-70", "format bug", "return rate shown 10x too small", BLOCK, gen.dashboard(PERIOD, fk, bars),
                 reading(PERIOD, fk, bars), src, prev)
            fk2 = [("Revenue", f"₹ {t[0] * 100:.0f} L"), kp[1], kp[2]]
            case("D-71", "format bug", "revenue in lakh, chart in crore (right number)", FIX,
                 gen.dashboard(PERIOD, fk2, bars), reading(PERIOD, fk2, bars), src, prev)
        if k == 8:
            rd = reading(PERIOD, kp, bars)
            rd["charts"][0]["bars"][0]["value_text"] = f"{bars['North'] + 0.5:.2f}"
            case("D-80", "model slips", "model misreads a correct bar label", SEND, base(), rd, src, prev)
            rd = reading(PERIOD, kp, bars)
            rd["kpis"][1]["value_text"] = kp[1][1].replace(",", "")
            case("D-81", "model slips", "model drops the thousands comma", SEND, base(), rd, src, prev)
            rd = reading(PERIOD, kp, bars)
            rd["period_text"] = "15 - 21 Dec 2026"
            case("D-82", "model slips", "model adds spaces in the period", SEND, base(), rd, src, prev)
            rd = reading(PERIOD, kp, bars, ymin=None)
            case("D-83", "model slips", "model doesn't report the axis range", SEND, base(), rd, src, prev)
    return cases


def sheet(rows, paths) -> None:
    """A few of the harder screenshots with what the agent said, for the README."""
    from PIL import ImageDraw, ImageFont
    fp = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font = ImageFont.truetype(fp, 14) if Path(fp).exists() else ImageFont.load_default()
    pick = [r for r in rows if r[0] in ("D-03", "D-30", "D-53", "D-71", "D-32", "D-80")]
    tw, th = 400, 240
    out = Image.new("RGB", (3 * (tw + 12) + 12, 2 * (th + 48) + 12), "white")
    d = ImageDraw.Draw(out)
    for i, (cid, _, why, exp, got, ok, code) in enumerate(pick):
        x, y = 12 + (i % 3) * (tw + 12), 12 + (i // 3) * (th + 48)
        im = Image.open(paths[cid]).convert("RGB")
        im.thumbnail((tw, th))
        out.paste(im, (x, y))
        d.text((x, y + im.height + 4), why[:52], font=font, fill=(31, 41, 55))
        d.text((x, y + im.height + 22), f"{'✓' if ok else '✗'} {got}" + (f" · {code}" if code else "")
               + ("" if ok else f" (expected {exp})"), font=font, fill=(21, 128, 61) if ok else (185, 28, 28))
    out.save(ROOT / "evals" / "hard_cases.png", optimize=True)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="dash_eval_"))
    rules = load_rules(ROOT / "rules" / "qa_rules.json")
    t = rules["template"]
    order = [SEND, FIX, BLOCK]
    rows, paths = [], {}
    cases = build(work)
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        keep = set(live.spread([c[0] for c in cases if c[1] != "model slips"], 4))
        cases = [c for c in cases if c[0] in keep]
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
    for cid, group, why, exp, img, rd, src, prev in cases:
        paths[cid] = img
        d = Dashboard(cid, img.name, PERIOD, str(src), str(prev))
        if meter is not None:
            try:
                rd = meter.assess(img, f"Dashboard {cid}.").assessment.model_dump()
            except live.ModelFailed as e:
                rows.append((cid, group, why + " (model answer unusable)", exp, "FAILED", False, str(e)[:60]))
                continue
        heights = bar_heights(img, tuple(t["bar_rgb"]), t["rgb_tolerance"])
        f = check(d, DashboardReading.model_validate(rd), load_source(src), load_source(prev), rules, heights)
        got = max((x.route for x in f), key=order.index, default=SEND)
        rows.append((cid, group, why, exp, got, got == exp, f[0].code if f else ""))
    n, passed = len(rows), sum(r[5] for r in rows)
    sent_wrong = [r for r in rows if r[3] == BLOCK and r[4] != BLOCK]
    false_block = [r for r in rows if r[3] != BLOCK and r[4] == BLOCK]
    groups: dict[str, list[int]] = {}
    for r in rows:
        groups.setdefault(r[1], [0, 0])
        groups[r[1]][0] += r[5]
        groups[r[1]][1] += 1
    lines = ["# Dashboard QA scenario eval", "",
             f"**{passed}/{n} scenarios pass ({passed / n:.0%})** · wrong numbers that would have been sent: "
             f"{len(sent_wrong)} · false blocks: {len(false_block)}", "",
             "Screenshots are generated fresh on each run; the model's reading is simulated from what was drawn, "
             "plus the slips in the last group, so this measures the checks.", "", "| Group | Pass |", "|---|---|"]
    lines += [f"| {g} | {a}/{b} |" for g, (a, b) in groups.items()]
    lines += ["", "| Case | Scenario | Expected | Got | First finding | |", "|---|---|---|---|---|---|"]
    lines += [f"| {c} | {w} | {e} | {g} | {code} | {'✅' if ok else '❌'} |" for c, _, w, e, g, ok, code in rows]
    misses = [r for r in rows if not r[5]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {c} ({w}): {g}, expected {e} ({code or 'no finding'})"
                                                 for c, _, w, e, g, ok, code in misses]
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        lines += ["", "![Some of the harder cases](hard_cases.png)"]
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
        sheet(rows, paths)
    for c, _, w, e, g, ok, code in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {c}  {e:<5} {g:<5} {w}  {code}")
    print(f"\n{'model: ' if meter else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); would-send-wrong {len(sent_wrong)}; "
          f"false blocks {len(false_block)}")
    if meter:
        print(live.line(meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
