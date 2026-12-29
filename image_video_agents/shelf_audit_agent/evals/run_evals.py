"""Scenario eval: harder shelf photos drawn fresh on each run, in two sets.

- dev: cases used while improving the audit.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

The model's reading is simulated from what was drawn (facings per product, price tags, gaps, foreign
products), with deliberate slips where a case says so. The pixel gap check runs for real.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 3 shelf photos per set with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import copy
import shutil
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_photos as gen  # noqa: E402
from shelf_agent.audit import audit_photo, load_planogram  # noqa: E402
from shelf_agent.schemas import ObservedProduct, PriceTag, ShelfObservation, ShelfReading  # noqa: E402
from shelf_agent.vision import VisionCall  # noqa: E402
from shelf_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (6, 6)   # model mode, default sample
PLAN = load_planogram(ROOT / "samples" / "planogram.json")
FOREIGN = {"sku": "VM-OAT-1KG", "name": "Value Oats 1kg", "brand": "ValueMart", "color": [150, 150, 150], "width_cm": 12}


def gap_out(layout, shelf, sku, keep=0):
    idx = [k for k, i in enumerate(layout[shelf]["items"]) if i.get("sku") == sku]
    for k in idx[keep:]:
        layout[shelf]["items"][k] = gen.gap(layout[shelf]["items"][k]["width_cm"])


def L(fn=None):
    lay = gen.plan_layout()
    if fn:
        fn(lay)
    return lay


def oos_coconut(l): gap_out(l, 1, "HB-COC-1L")
def two_prices(l): l[0]["tags"] = [(x, p + 20 if s in ("SF-OAT-500", "HB-FLK-475") else p, s) for x, p, s in l[0]["tags"]]


def foreign_in_gap(l):
    idx = [k for k, i in enumerate(l[0]["items"]) if i.get("sku") == "SF-OAT-500"]
    l[0]["items"][idx[2]] = dict(FOREIGN)


def wrong_shelf(l):
    idx = [k for k, i in enumerate(l[0]["items"]) if i.get("sku") == "SF-OAT-500"]
    oat = l[0]["items"][idx[2]]
    l[0]["items"][idx[2]] = gen.gap(oat["width_cm"])
    l[2]["items"].append(dict(oat))


def two_adjacent_out(l):
    gap_out(l, 1, "SF-JUI-1L")
    gap_out(l, 1, "SF-JUA-1L")


def half_juice(l): gap_out(l, 1, "HB-COC-1L", keep=2)


def pushed_left(l):
    """Shoppers took two muesli boxes and staff pushed the rest left: all products there, gap at the shelf end."""
    idx = [k for k, i in enumerate(l[0]["items"]) if i.get("sku") == "SF-MUE-750"]
    removed = [l[0]["items"].pop(idx[-1])]
    l[0]["items"].append(gen.gap(removed[0]["width_cm"]))


def no_tag(l): l[1]["tags"] = [t for t in l[1]["tags"] if t[2] != "HB-COC-1L"]


def extra_own(l):
    idx = [k for k, i in enumerate(l[2]["items"]) if i.get("sku") == "HB-HON-500"]
    jam = next(i for i in l[2]["items"] if i.get("sku") == "SF-JAM-500")
    l[2]["items"][idx[-1]] = dict(jam)


CASES = {
    "dev": {
        "D01": ("on plan", L(), {}, set()),
        "D02": ("a juice sold out", L(oos_coconut), {}, {("OUT_OF_STOCK", "HB-COC-1L")}),
        "D03": ("photo far too dark", L(), {"darken": 0.4}, {("PHOTO_UNUSABLE", "-")}),
        "D04": ("model misses a gap and counts full facings", L(oos_coconut), {"slip": "fill_gaps"}, {("RECOUNT", "HB-COC-1L")}),
        "D05": ("two tags show the wrong price", L(two_prices), {}, {("PRICE_MISMATCH", "SF-OAT-500"), ("PRICE_MISMATCH", "HB-FLK-475")}),
        "D06": ("competitor oats in an oats facing", L(foreign_in_gap), {}, {("FOREIGN_PRODUCT", "ValueMart"), ("LOW_FACINGS", "SF-OAT-500")}),
        "D07": ("oats box put on the wrong shelf", L(wrong_shelf), {}, {("EXTRA_FACINGS", "SF-OAT-500"), ("LOW_FACINGS", "SF-OAT-500")}),
        "D08": ("soft focus, heavy JPEG", L(), {"blur": 1.6, "quality": 55}, set()),
    },
    "held_out": {
        "H01": ("two neighbouring juices sold out", L(two_adjacent_out), {}, {("OUT_OF_STOCK", "SF-JUI-1L"), ("OUT_OF_STOCK", "SF-JUA-1L")}),
        "H02": ("half the coconut water gone", L(half_juice), {}, {("LOW_FACINGS", "HB-COC-1L")}),
        "H03": ("dim but readable photo", L(), {"darken": 0.72}, set()),
        "H04": ("muesli pushed left, gap at the shelf end", L(pushed_left), {}, {("LOW_FACINGS", "SF-MUE-750")}),
        "H05": ("tag right, model misreads one price", L(), {"slip": "misread_price"}, set()),
        "H06": ("price tag missing under a product", L(no_tag), {}, {("TAG_MISSING", "HB-COC-1L")}),
        "H07": ("an extra jam where honey should be", L(extra_own), {}, {("EXTRA_FACINGS", "SF-JAM-500"), ("LOW_FACINGS", "HB-HON-500")}),
        "H08": ("too dark and the model says it's fine", L(), {"darken": 0.4, "slip": "says_usable"}, {("PHOTO_UNUSABLE", "-")}),
    },
}


class SimVision:
    name = model = "simulated"

    def __init__(self, layout, opts):
        self.layout, self.opts = layout, opts

    def read(self, photo, planogram):
        slip = self.opts.get("slip")
        dark = self.opts.get("darken", 1.0) < 0.5
        if dark and slip != "says_usable":
            return VisionCall(ShelfReading(usable=False, quality_issue="too dark to read", shelves=[]), "sim")
        shelves = []
        for n, sh in enumerate(self.layout, 1):
            counts: OrderedDict = OrderedDict()
            gaps = 0
            for it in sh["items"]:
                if it.get("gap"):
                    gaps += 1
                    continue
                key = (it["sku"], it["name"], it["brand"])
                counts[key] = counts.get(key, 0) + 1
            plan_skus = {s["sku"] for s in planogram["shelves"][n - 1]["slots"]}
            if slip == "fill_gaps":
                for slot in planogram["shelves"][n - 1]["slots"]:
                    counts[(slot["sku"], slot["name"], slot["brand"])] = slot["facings"]
                gaps = 0
            all_skus = {s["sku"] for sh2 in planogram["shelves"] for s in sh2["slots"]}
            products = [ObservedProduct(sku=k[0] if k[0] in all_skus else "", name=k[1], brand=k[2], facings=c)
                        for k, c in counts.items()]
            tags = [PriceTag(sku=s, price=p) for _, p, s in sh["tags"]]
            if slip == "misread_price" and n == 3 and tags:
                tags[0] = PriceTag(sku=tags[0].sku, price=tags[0].price + 100)
            shelves.append(ShelfObservation(shelf=n, products=products, price_tags=tags, empty_spaces=gaps))
            del plan_skus
        return VisionCall(ShelfReading(usable=True, shelves=shelves), "sim")


def render(layout, opts, out):
    from PIL import Image, ImageFilter
    gen.draw_store(layout, out, darken=opts.get("darken", 1.0), seed=5)
    if opts.get("blur") or opts.get("quality"):
        img = Image.open(out).filter(ImageFilter.GaussianBlur(opts.get("blur", 0)))
        img.save(out, "JPEG", quality=opts.get("quality", 86))


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="shelf_eval_"))
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read": 1})
    for s in sets:
        rows = []
        for name, (why, layout, opts, want) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and ('slip' in v[2]))}, 3).items():
            png = work / f"{name}.jpg"
            render(copy.deepcopy(layout), opts, png)
            try:
                res = audit_photo(png, PLAN, meter or SimVision(layout, opts))
            except live.ModelFailed as e:
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            got = {(f.type, f.sku) for f in res.findings}
            problems = []
            if want - got:
                problems.append("missed " + ", ".join(f"{a} {b}" for a, b in sorted(want - got)))
            if got - want:
                problems.append("extra " + ", ".join(f"{a} {b}" for a, b in sorted(got - want)))
            shown = ", ".join(f"{a} {b}" for a, b in sorted(got)) or "no findings"
            rows.append((name, why, shown, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# Shelf audit scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means the findings match exactly: every expected finding, nothing extra. The held-out set was "
              "written and committed with the dev set before any tuning and is never used to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Findings | Problems | |", "|---|---|---|---|---|"]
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
