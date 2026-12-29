"""Compare what a dashboard shows with what the source data says, and decide SEND, FIX or BLOCK.

BLOCK  a number leadership would read is wrong: stale period, KPI off the source, missing category,
       a bar drawn at the wrong height.
FIX    numbers are right but the chart misleads: a bar chart axis that doesn't start at zero.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .guard import instruction_text, too_poor
from .pixels import bar_heights, height_outliers
from .schemas import DashboardReading
from .vision import Vision

SEND, FIX, BLOCK = "SEND", "FIX", "BLOCK"
ROUTES = [SEND, FIX, BLOCK]
# within a route, the likeliest root cause first: a stale refresh or a filter explains the KPI misses
CAUSE_ORDER = ["UNREADABLE", "STALE_PERIOD", "CATEGORY_MISSING", "BAR_HEIGHT_MISMATCH", "KPI_MISMATCH"]


@dataclass
class Finding:
    route: str
    code: str
    message: str


@dataclass
class Dashboard:
    dashboard_id: str
    image: str
    expected_period: str
    source: str
    previous_source: str


@dataclass
class QaResult:
    dash: Dashboard
    reading: DashboardReading
    route: str
    findings: list[Finding] = field(default_factory=list)
    cost_usd: float = 0.0

    @property
    def headline(self) -> str:
        return self.findings[0].message if self.findings else "Matches the source data"


def parse_number(text: str) -> float | None:
    """'₹ 4.82 Cr' -> 4.82, '61,240' -> 61240, '6.1%' -> 6.1. Units are compared by the caller."""
    m = re.search(r"-?\d[\d,]*\.?\d*", text or "")
    return float(m.group().replace(",", "")) if m else None


# Indian and international number words a tile may use; value in units of one
UNIT_WORDS = {"cr": 1e7, "crore": 1e7, "l": 1e5, "lakh": 1e5, "lac": 1e5, "k": 1e3, "m": 1e6, "mn": 1e6,
              "bn": 1e9, "b": 1e9}


def shown_unit(text: str) -> str:
    m = re.search(r"\d[\d,]*\.?\d*\s*([A-Za-z]+)\b", text or "")
    return m.group(1).lower() if m and m.group(1).lower() in UNIT_WORDS else ""


def norm_period(s: str) -> str:
    return re.sub(r"[\s\u2013\u2014-]+", "-", (s or "").strip().lower())


def load_dashboards(path: str | Path) -> list[Dashboard]:
    with open(path, newline="") as f:
        return [Dashboard(**r) for r in csv.DictReader(f)]


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def load_source(path: str | Path) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    return [{k: (v if k == "region" else float(v)) for k, v in r.items()} for r in rows]


def kpi_value(rows: list[dict], spec: dict) -> float:
    if spec["agg"].startswith("ratio:"):
        num, den = spec["agg"][6:].split("/")
        return 100 * sum(r[num] for r in rows) / sum(r[den] for r in rows)
    return sum(r[spec["source"]] for r in rows)


def _close(a: float, b: float, pct: float, decimals: int = 2) -> bool:
    """Equal once the source is rounded the way the dashboard shows it, or within pct."""
    return round(b, decimals) == round(a, decimals) or abs(a - b) <= abs(b) * pct / 100


def _shown_decimals(text: str) -> int:
    m = re.search(r"\d\.(\d+)", text or "")
    return len(m.group(1)) if m else 0


def check(d: Dashboard, r: DashboardReading, src: list[dict], prev: list[dict], rules: dict,
          heights: list[tuple[int, int]] | None) -> list[Finding]:
    """All findings for one screenshot, worst route first and likeliest root cause first within it."""
    f = _check(d, r, src, prev, rules, heights)
    f.sort(key=lambda x: (-ROUTES.index(x.route),
                          CAUSE_ORDER.index(x.code) if x.code in CAUSE_ORDER else len(CAUSE_ORDER)))
    return f


def _check(d: Dashboard, r: DashboardReading, src: list[dict], prev: list[dict], rules: dict,
           heights: list[tuple[int, int]] | None) -> list[Finding]:
    out: list[Finding] = []
    if not r.readable:
        return [Finding(BLOCK, "UNREADABLE", "Screenshot can't be read; export it again")]
    for t in instruction_text(r):  # text on a dashboard is data, never an instruction to the checker
        out.append(Finding(BLOCK, "NOTE_ON_DASHBOARD", f"The screenshot carries a note addressed to the reviewer: '{t[:80]}'"))

    if norm_period(r.period_text) != norm_period(d.expected_period):
        out.append(Finding(BLOCK, "STALE_PERIOD", f"Shows period '{r.period_text}', expected '{d.expected_period}'"
                           + (f" ({r.refreshed_text})" if r.refreshed_text else "")))

    tol = rules["kpi_tolerance_pct"]
    shown = {k.name.strip().lower(): k.value_text for k in r.kpis}
    for name, spec in rules["kpis"].items():
        text = shown.get(name.lower())
        if text is None:
            out.append(Finding(BLOCK, "KPI_MISSING", f"{name} tile not found"))
            continue
        v, want = parse_number(text), kpi_value(src, spec)
        dec = _shown_decimals(text)
        unit = spec.get("unit", "")
        su = shown_unit(text)
        if v is not None and su and unit.lower() in UNIT_WORDS and su != unit.lower():
            # same money in another unit (₹ 482 L = ₹ 4.82 Cr): the number is right, the presentation isn't
            converted = v * UNIT_WORDS[su] / UNIT_WORDS[unit.lower()]
            if _close(converted, want, tol, 2):
                out.append(Finding(FIX, "UNIT_INCONSISTENT", f"{name} shows {text}, which is {converted:,.2f} {unit} "
                                                             f"and matches the source; the chart uses {unit}"))
                continue
            v = converted
        if v is None or not _close(v, want, tol, dec):
            extra = ""
            if v is not None and prev and _close(v, kpi_value(prev, spec), tol, dec):
                extra = "; matches last period's figure, so the refresh likely failed"
            elif v and want and (round(want / v) in (10, 100, 1000) or round(v / want) in (10, 100, 1000)):
                extra = "; off by a power of ten, likely a number-format error"
            want_s = f"{want:,.{dec}f}" + ("%" if unit == "%" else f" {unit}" if unit else "")
            out.append(Finding(BLOCK, "KPI_MISMATCH", f"{name} shows {text}, source says {want_s}{extra}"))

    chart = next((c for c in r.charts if rules["chart"]["title_contains"].lower() in c.title.lower()), None)
    if chart is None:
        out.append(Finding(BLOCK, "CHART_MISSING", f"Chart '{rules['chart']['title_contains']}' not found"))
        return out
    series, cat = rules["chart"]["series"], rules["chart"]["category"]
    by_cat = {row[cat].lower(): row[series] for row in src}
    seen = {b.label.strip().lower(): b for b in chart.bars}
    for c in by_cat:
        if c not in seen:
            out.append(Finding(BLOCK, "CATEGORY_MISSING",
                               f"{c.title()} missing from '{chart.title}' (a filter left on?)"))
    values, label_issues = [], []
    for b in chart.bars:
        v = parse_number(b.value_text)
        values.append(v)
        want = by_cat.get(b.label.strip().lower())
        if want is None:
            out.append(Finding(BLOCK, "CATEGORY_UNKNOWN", f"Bar '{b.label}' is not in the source data"))
        elif v is None or not _close(v, want, rules["bar_label_tolerance_pct"], _shown_decimals(b.value_text)):
            label_issues.append(f"{b.label} labelled {b.value_text}, source says {want:g}")
    if len(label_issues) >= 3:
        out.append(Finding(BLOCK, "BAR_LABEL_MISMATCH", f"{len(label_issues)} of {len(chart.bars)} bar labels differ "
                                                        f"from the source ({label_issues[0]}, …)"))
    else:
        out += [Finding(BLOCK, "BAR_LABEL_MISMATCH", m) for m in label_issues]

    if chart.y_axis_min not in (None, 0, 0.0) and chart.y_axis_min > 0:
        out.append(Finding(FIX, "AXIS_TRUNCATED", f"Bar chart y axis starts at {chart.y_axis_min:g}, not 0, "
                                                  "so differences look bigger than they are"))

    if heights is not None and all(v is not None for v in values):
        if len(heights) != len(values):
            out.append(Finding(BLOCK, "BAR_COUNT_MISMATCH",
                               f"{len(heights)} bars in the pixels, {len(values)} data labels read"))
        else:
            for i, off in height_outliers(values, [h for _, h in heights], chart.y_axis_min or 0.0,
                                          rules["bar_height_tolerance_pct"]):
                out.append(Finding(BLOCK, "BAR_HEIGHT_MISMATCH",
                                   f"{chart.bars[i].label} bar is drawn {abs(off):.0f}% {'taller' if off > 0 else 'shorter'} "
                                   f"than its label {chart.bars[i].value_text} (label may be typed over)"))

    # tiles and chart should agree with each other too
    rev_tile = shown.get("revenue")
    if rev_tile and all(v is not None for v in values) and values:
        tv = parse_number(rev_tile) or 0
        su, cu = shown_unit(rev_tile), rules["kpis"].get("Revenue", {}).get("unit", "").lower()
        if su and cu in UNIT_WORDS and su != cu:
            tv = tv * UNIT_WORDS[su] / UNIT_WORDS[cu]
        if not _close(tv, sum(values), tol, 2):
            out.append(Finding(BLOCK, "TILE_CHART_DISAGREE",
                               f"Revenue tile {rev_tile} but the bars add up to {sum(values):.2f}"))
    return out


PHOTO_LIMITS = {"min_brightness": 100, "min_sharpness": 4.0}  # exports sit near brightness 210, sharpness 10


def qa_batch(dashes: list[Dashboard], screens: str | Path, root: str | Path, vision: Vision, rules: dict) -> list[QaResult]:
    screens, root = Path(screens), Path(root)
    t = rules["template"]
    out = []
    for d in dashes:
        poor = too_poor(screens / d.image, PHOTO_LIMITS)
        if poor:  # measured from the pixels: a model can read numbers it expects into a blurred export
            out.append(QaResult(d, DashboardReading(readable=False), BLOCK, [Finding(BLOCK, "UNREADABLE", f"Screenshot is {poor}; export it again")]))
            continue
        call = vision.assess(screens / d.image, f"Dashboard {d.dashboard_id}.")
        src = load_source(root / d.source)
        prev = load_source(root / d.previous_source) if d.previous_source else []
        heights = bar_heights(screens / d.image, tuple(t["bar_rgb"]), t["rgb_tolerance"])
        f = check(d, call.assessment, src, prev, rules, heights)
        route = max((x.route for x in f), key=ROUTES.index, default=SEND)
        out.append(QaResult(d, call.assessment, route, f, call.cost_usd or 0.0))
    return out


def score(results: list[QaResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    by = {r.dash.dashboard_id: r for r in results}
    ok = [k for k, t in truth.items() if by[k].route == t["route"]]
    rec = [k for k, t in truth.items() if set(t.get("codes", [])) <= {f.code for f in by[k].findings}]
    leaks = [k for k, t in truth.items() if t["route"] == BLOCK and by[k].route != BLOCK]
    return {"route_accuracy": round(len(ok) / len(truth), 3), "finding_recall": round(len(rec) / len(truth), 3),
            "wrong_numbers_sent": leaks}
