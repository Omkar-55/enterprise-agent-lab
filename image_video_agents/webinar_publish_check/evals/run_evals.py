"""Scenario eval: webinar recordings rendered fresh on each run, in two sets.

- dev: cases used while improving the pipeline.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

The model's readings are simulated from what was drawn (each slide's title, markings and footer; each pop-up's
text), with deliberate slips where a case says so.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 2 recordings per set, one call per slide and pop-up with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_webinars as gen  # noqa: E402
from make_sample_webinars import Slide, Webinar  # noqa: E402
from webinar_agent.publish import check_recording, load_rules  # noqa: E402
from webinar_agent.schemas import OverlayReading, SlideReading  # noqa: E402
from webinar_agent.vision import Call  # noqa: E402
from webinar_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.75, "held_out": 0.50}
EVAL_MODEL_CALLS = (14, 30)   # model mode, default sample
RULES = load_rules(ROOT / "rules" / "publish_rules.json")

T = Slide("Northwind Live: spring update", section=True)
A = Slide("Agenda", ["What's new", "Demo", "Q&A"])
SEC = Slide("What's new", section=True, accent=(124, 58, 237))
N1 = Slide("New: scenario planning", ["Compare three demand scenarios", "Share a plan with a link"])
N2 = Slide("New: alerts", ["Stock-out risk by store", "Daily digest by email"], builds=1)
QA = Slide("Q&A", section=True, accent=(5, 150, 105))
BYE = Slide("Thank you", ["Slides follow by email"])
ROAD = Slide("Roadmap: H2", ["Supplier portal", "Partner beta"], marking="INTERNAL ONLY - DO NOT DISTRIBUTE")
DEAL = Slide("Renewal terms for key accounts", ["12% uplift cap", "Two-year lock"], marking="CONFIDENTIAL")


def W(name, timeline, seconds, **kw):
    return Webinar(name, timeline, seconds, **kw)


CASES = {
    "dev": {
        "D01": ("clean webinar, nothing to cut", W("D01", [(0, T), (4, A), (9, SEC), (12, N1), (20, QA), (25, BYE)], 30), {"verdict": "READY"}),
        "D02": ("marked slide shown twice", W("D02", [(0, T), (4, N1), (10, ROAD), (15, N1), (20, ROAD), (24, BYE)], 30), {}),
        "D03": ("bullets build one by one on two slides", W("D03", [(0, T), (4, N2), (14, Slide("Builds", ["one", "two", "three", "four"], builds=1)), (24, BYE)], 30), {}),
        "D04": ("pop-up during a section slide", W("D04", [(0, T), (4, SEC), (10, N1), (18, BYE)], 24,
                                                  toasts=[(5, 8, "Mia · direct message", "running 5 min late")]), {}),
        "D05": ("the word confidential in an ordinary title", W("D05", [(0, T), (4, Slide("How we keep your data confidential", ["Encryption at rest", "Access reviews"])), (12, BYE)], 18),
                {"verdict": "READY"}),
        "D06": ("presenter flicks past a marked slide in 1.2 s", W("D06", [(0, T), (4, N1), (12, DEAL), (13.2, N2), (22, BYE)], 28), {}),
        "D07": ("two pop-ups back to back", W("D07", [(0, T), (4, N1), (16, BYE)], 22,
                                             toasts=[(6, 8, "Sam · email", "Invoice 4417 approved"), (8.4, 10.5, "Ola · chat", "lunch?")]), {}),
        "D08": ("most of the recording is marked", W("D08", [(0, T), (3, ROAD), (12, DEAL), (20, BYE)], 24), {"verdict": "HOLD"}),
        "D09": ("model misses the band's text", W("D09", [(0, T), (4, N1), (10, ROAD), (16, BYE)], 22), {"slip": "miss_marking"}),
    },
    "held_out": {
        "H01": ("marking only in the footer, no band", W("H01", [(0, T), (4, N1), (10, Slide("Margin by region", ["South leads", "East recovers"],
                footer="Internal use only · Finance", restricted=True)), (17, BYE)], 22), {}),
        "H02": ("amber DRAFT band instead of red", W("H02", [(0, T), (4, Slide("Launch dates", ["May: EU", "June: US"], marking="DRAFT - NOT FOR RELEASE",
                marking_colour=(245, 158, 11))), (11, N1), (17, BYE)], 22), {}),
        "H03": ("pop-up across a slide change", W("H03", [(0, T), (4, N1), (10, N2), (18, BYE)], 24, toasts=[(8.5, 11.5, "Kai · chat", "send the deck after?")]), {}),
        "H04": ("a marked section divider", W("H04", [(0, T), (4, SEC), (8, N1), (14, Slide("Internal roadmap", section=True, marking="INTERNAL ONLY")), (18, ROAD), (24, QA), (28, BYE)], 32), {}),
        "H05": ("a big red bar chart (not a marking)", W("H05", [(0, T), (4, Slide("Where stock-outs happen", ["Fresh", "Frozen", "Dry"], red_chart=True)), (12, BYE)], 18),
                {"verdict": "READY"}),
        "H06": ("marked slide on screen for 0.8 s", W("H06", [(0, T), (4, N1), (10, ROAD), (10.8, N2), (18, BYE)], 24), {}),
        "H07": ("same slide three times between others", W("H07", [(0, T), (3, N1), (7, A), (11, N1), (15, N2), (19, N1), (23, BYE)], 28), {}),
        "H08": ("model misses a footer-only marking", W("H08", [(0, T), (4, Slide("Pipeline by rep", ["Top 5 deals", "Slipped deals"],
                footer="Confidential · Sales leadership", restricted=True)), (11, BYE)], 16), {"slip": "miss_marking"}),
    },
}


class SimVision:
    """Matches each slide picture to the slide that was drawn, then answers like a careful reader."""
    name = model = "simulated"

    def __init__(self, wb: Webinar, slip=None):
        self.wb, self.slip = wb, slip
        self.slides = []
        for _, s in wb.timeline:
            if s not in self.slides:
                self.slides.append(s)
        self.pics = [np.asarray(gen.draw_slide(s, 1.0).convert("L").resize((160, 90)), np.float32) for s in self.slides]

    def read_slide(self, rec, idx, png):
        g = np.asarray(Image.open(png).convert("L").resize((160, 90)), np.float32)
        s = self.slides[int(np.argmin([np.abs(g - p).mean() for p in self.pics]))]
        marks = [s.marking] if s.marking else []
        footer = s.footer
        if self.slip == "miss_marking":
            marks, footer = [], ("Northwind Analytics" if s.restricted else footer)
        return Call(SlideReading(title=s.title, is_section_divider=s.section, markings=marks, footer=footer))

    def read_overlay(self, rec, idx, png):
        _, _, sender, text = self.wb.toasts[min(idx, len(self.wb.toasts) - 1)]
        return Call(OverlayReading(kind="notification", sender=sender, text=text, personal_or_internal=True))


def judge(res, truth, expect):
    problems = []
    for c in truth["cuts"]:
        covered = sum(max(0, min(c["end"], k.end) - max(c["start"], k.start)) for k in res.cuts)
        if covered < 0.9 * (c["end"] - c["start"]):
            problems.append(f"leaked {c['reason']} {c['start']:g}-{c['end']:g}s ({covered:.1f}s cut)")
    over = sum(k.end - k.start for k in res.cuts) - sum(max(0, min(c["end"], k.end) - max(c["start"], k.start))
                                                        for k in res.cuts for c in truth["cuts"])
    if over > 1.0 + 0.8 * len([c for c in truth["cuts"] if c["reason"] == "notification"]):
        problems.append(f"over-cut {over:.1f}s")
    if len(res.slides) != truth["unique_slides"]:
        problems.append(f"{len(res.slides)} slides, expected {truth['unique_slides']}")
    if [c for _, c in res.chapters] != truth["chapters"]:
        problems.append(f"chapters {[c for _, c in res.chapters]}")
    if "verdict" in expect and res.verdict != expect["verdict"]:
        problems.append(f"verdict {res.verdict}, expected {expect['verdict']}")
    return problems


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="webinar_eval_"))
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read_slide": 1, "read_overlay": 1})
    for s in sets:
        rows = []
        for name, (why, wb, expect) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and ('slip' in v[2]))}, 2).items():
            truth = gen.render(wb, work / f"{name}.mp4")
            try:
                res = check_recording(name, work / f"{name}.mp4", meter or SimVision(wb, expect.get("slip")), RULES, work)
            except live.ModelFailed as e:
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            problems = judge(res, truth, expect)
            got = f"{res.verdict}; " + (", ".join(f"{c.start:g}-{c.end:g}s" for c in res.cuts) or "no cuts")
            rows.append((name, why, got, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{got}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# Webinar publish check scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means nothing that must be cut is left in (at least 90% of each marked slide or pop-up is cut), "
              "nothing else is cut beyond the pop-up padding, the slide count and chapters are right, and the verdict "
              "matches where the case sets one. The held-out set was written and committed with the dev set before any "
              "tuning and is never used to tune.", ""]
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
