"""Scenario eval: one-element test screens with exactly known colours and sizes, in two sets.

Each case draws a phone screenshot (2 px per point) with one element whose contrast ratio or tap size sits
close to a WCAG line, and gives the audit the element the way a model would report it. The pixel
measurements then decide. The colours are computed to hit an exact contrast ratio.

- dev: cases used while improving the checks.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 3 screens per set with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import io
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]

from a11y_agent.audit import audit  # noqa: E402
from a11y_agent.pixels import luminance  # noqa: E402
from a11y_agent.schemas import Element, ScreenReading  # noqa: E402
from a11y_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (6, 6)   # model mode, default sample
W, H = 780, 600


def font(size, bold=False):
    p = f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"
    return ImageFont.truetype(p, size) if Path(p).exists() else ImageFont.load_default()


def grey_for(ratio: float, bg=(255, 255, 255)) -> tuple:
    """The grey whose contrast against `bg` is closest to `ratio` without going under it (darker on a light
    background, lighter on a dark one). Grey levels are whole numbers, so "exactly 4.5:1" is the first level
    at or above 4.5."""
    lb = luminance(bg)
    best = None
    for v in range(256):
        c = (v, v, v)
        lc = luminance(c)
        r = (max(lb, lc) + 0.05) / (min(lb, lc) + 0.05)
        if (lc < lb) == (lb > 0.18) and r >= ratio and (best is None or r < best[1]):
            best = (c, r)
    return best[0]


def to_1000(x0, y0, x1, y1):
    return [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)]


def text_case(ratio, size, bg=(255, 255, 255), kind="text", bold=False, fg=None, gradient_to=None, jpeg=None, label="Account balance"):
    def draw(path):
        img = Image.new("RGB", (W, H), bg)
        d = ImageDraw.Draw(img)
        if gradient_to:
            for x in range(W):
                k = x / (W - 1)
                d.line([(x, 0), (x, H)], fill=tuple(round(bg[i] + (gradient_to[i] - bg[i]) * k) for i in range(3)))
        colour = fg or grey_for(ratio, bg)
        f = font(size, bold)
        d.text((60, 200), label, font=f, fill=colour)
        w = d.textlength(label, font=f)
        save(img, path, jpeg)
        return [Element(id=1, kind=kind, label=label, box=to_1000(54, 194, 66 + w, 206 + size * 1.2))]
    return draw


def input_case(border_ratio, labelled=True):
    def draw(path):
        img = Image.new("RGB", (W, H), (255, 255, 255))
        d = ImageDraw.Draw(img)
        if labelled:
            d.text((50, 150), "Email", font=font(30, True), fill=(40, 40, 40))
        d.rounded_rectangle((40, 200, 740, 310), 16, outline=grey_for(border_ratio), width=3)
        save(img, path)
        return [Element(id=1, kind="input", label="Email", box=to_1000(40, 200, 740, 310), has_visible_label=labelled)]
    return draw


def button_case(w_px, h_px, label="", fill=(18, 52, 110), text=(255, 255, 255)):
    def draw(path):
        img = Image.new("RGB", (W, H), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((100, 200, 100 + w_px, 200 + h_px), 10, fill=fill)
        if label:
            f = font(32, True)
            tw = d.textlength(label, font=f)
            d.text((100 + (w_px - tw) / 2, 200 + h_px / 2 - 20), label, font=f, fill=text)
        else:
            d.text((100 + w_px / 2 - 9, 200 + h_px / 2 - 14), "✕", font=font(26, True), fill=text)
        save(img, path)
        return [Element(id=1, kind="button", label=label, box=to_1000(100, 200, 100 + w_px, 200 + h_px), icon_only=not label)]
    return draw


def link_case(h_px):
    def draw(path):
        img = Image.new("RGB", (W, H), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.text((60, 200), "Forgot password?", font=font(28), fill=(18, 90, 200))
        save(img, path)
        return [Element(id=1, kind="link", label="Forgot password?", box=to_1000(54, 200 - (h_px - 34) / 2, 320, 200 + 34 + (h_px - 34) / 2))]
    return draw


def save(img, path, jpeg=None):
    if jpeg:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=jpeg)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    img.save(path)


BLUE = (18, 72, 160)
CASES = {
    "dev": {
        "D01": ("grey text at 4.6:1, normal size", text_case(4.6, 32), set()),
        "D02": ("grey text at 4.3:1, normal size", text_case(4.3, 32), {"CONTRAST_TEXT"}),
        "D03": ("large heading at 3.2:1", text_case(3.2, 52, bold=True, kind="heading"), set()),
        "D04": ("input border at 2.8:1", input_case(2.8), {"CONTRAST_CONTROL"}),
        "D05": ("icon button 20 x 20 pt", button_case(40, 40), {"TARGET_TOO_SMALL", "ICON_NO_NAME"}),
        "D06": ("button 40 x 40 pt with a label", button_case(80, 80, "Go"), {"TARGET_BELOW_PLATFORM"}),
        "D07": ("dark mode text at 5:1", text_case(5.0, 32, bg=(18, 18, 18)), set()),
        "D08": ("JPEG screenshot, text at 4.8:1", text_case(4.8, 32, jpeg=70), set()),
        "D09": ("small 12 pt text at 4.7:1", text_case(4.7, 24), set()),
    },
    "held_out": {
        "H01": ("text across a gradient: 4.6:1 at one end, 3.2:1 at the other",
                text_case(0, 32, fg=grey_for(4.6), gradient_to=(150, 150, 150), label="Statement ready to download now"), {"CONTRAST_TEXT"}),
        "H02": ("text at exactly 4.5:1", text_case(4.5, 32), set()),
        "H03": ("white label on a blue button", button_case(600, 110, "Sign in", fill=BLUE), set()),
        "H04": ("placeholder text at 3:1", text_case(3.0, 32, kind="placeholder", label="e.g. 1029384756"), {"CONTRAST_TEXT"}),
        "H05": ("labelled input, border at 3.2:1", input_case(3.2), set()),
        "H06": ("link with a 22 pt tall tap area", link_case(44), {"TARGET_TOO_SMALL"}),
        "H07": ("tiny 11 pt text at 4.6:1", text_case(4.6, 22), set()),
        "H08": ("red error text at about 5:1", text_case(0, 30, fg=(200, 40, 40), kind="error", label="Password is incorrect"), set()),
    },
}


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="a11y_eval_"))
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read": 1})
    for s in sets:
        rows = []
        for name, (why, draw, want) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and (False))}, 3).items():
            png = work / f"{name}.png"
            els = draw(png)
            try:
                rd = meter.read(png).reading if meter else ScreenReading(screen=name, elements=els)
            except live.ModelFailed as e:
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            res = audit(png, rd)
            got = {i.code for i in res.issues}
            m = res.measured.get(1, {})
            shown = (", ".join(sorted(got)) or "no issues") + (f" (measured {m['ratio']}:1)" if "ratio" in m else "")
            problems = []
            if want - got:
                problems.append("missed " + ", ".join(sorted(want - got)))
            if got - want:
                problems.append("extra " + ", ".join(sorted(got - want)))
            rows.append((name, why, shown, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# UI accessibility audit scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means exactly the expected checks fire for the element, nothing missed and nothing extra. The "
              "held-out set was written and committed with the dev set before any tuning and is never used to tune.", ""]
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
