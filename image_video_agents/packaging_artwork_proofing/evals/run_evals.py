"""Scenario eval: harder artwork proofs drawn fresh on each run, in two sets.

- dev: cases used while improving the checks.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

The model's reading of each proof is simulated from what was drawn (text, bold words, nutrition, barcode
digits, symbols, where each field sits), with deliberate slips where a case says so.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 3 proofs per set with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import io
import shutil
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_artwork as gen  # noqa: E402
from proof_agent.proof import APPROVE, RETURN, load_json, proof  # noqa: E402
from proof_agent.schemas import ArtworkReading, NutritionRow, TextField  # noqa: E402
from proof_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (6, 6)   # model mode, default sample
DECK = load_json(ROOT / "samples" / "copy_deck.json")
RULES = load_json(ROOT / "rules" / "proof_rules.json")
FD = DECK["fields"]
BASE = dict(FD, bold={"Milk"}, nutrition=dict(DECK["nutrition_per_100g"]), veg_mark=True, net_size=46, ean13=DECK["ean13"])
V1 = dict(BASE, product_name="Classic Salted Potato Chips",
          ingredients="Ingredients: Potato (64%), Sunflower Oil, Sea Salt, Milk Solids, Natural Flavour.")


def v(**kw):
    out = dict(BASE)
    for k, val in kw.items():
        out[k] = val
    return out


ING_PEANUT = "Ingredients: Potato (62%), Sunflower Oil, Sea Salt, Black Pepper, Milk Solids, Peanuts, Natural Flavour."
CASES = {
    "dev": {
        "D01": ("only the approved changes", v(), {"decision": APPROVE}),
        "D02": ("typo in the ingredients", v(ingredients=FD["ingredients"].replace("Sunflower Oil", "Sunflower Oli")),
                {"codes": {"COPY_MISMATCH"}}),
        "D03": ("milk not in bold", v(bold=set()), {"codes": {"ALLERGEN_NOT_EMPHASISED"}}),
        "D04": ("net quantity written 'Net 150gm'", v(net_quantity="Net 150gm"), {"codes": {"NET_QTY_FORMAT", "COPY_MISMATCH"}}),
        "D05": ("barcode with two digits swapped", v(ean13="8901234576906"), {"codes": {"BARCODE_INVALID"}}),
        "D06": ("a valid barcode from another SKU", v(ean13="8901234567913"), {"codes": {"BARCODE_WRONG"}}),
        "D07": ("fat value edited", v(nutrition=dict(DECK["nutrition_per_100g"], **{"Fat (g)": "31.4"})),
                {"codes": {"NUTRITION_MISMATCH", "UNREQUESTED_CHANGE"}}),
        "D08": ("barcode printed right, model misreads one digit", v(), {"decision": APPROVE, "slip": "barcode_digit"}),
        "D09": ("brand banner recoloured", v(), {"codes": {"UNREQUESTED_CHANGE"}, "edit": "banner"}),
    },
    "held_out": {
        "H01": ("peanuts added to the ingredients, not in bold", v(ingredients=ING_PEANUT, bold={"Milk"}),
                {"codes": {"ALLERGEN_NOT_EMPHASISED", "COPY_MISMATCH"}}),
        "H02": ("net quantity printed 3.4 mm tall", v(net_size=33), {"codes": {"NET_QTY_TOO_SMALL"}}),
        "H03": ("sodium row missing from the table", v(nutrition={k: x for k, x in DECK["nutrition_per_100g"].items() if k != "Sodium (mg)"}),
                {"codes": {"NUTRITION_MISMATCH"}}),
        "H04": ("two ingredients swapped round", v(ingredients=FD["ingredients"].replace("Sunflower Oil, Sea Salt", "Sea Salt, Sunflower Oil")),
                {"codes": {"COPY_MISMATCH"}}),
        "H05": ("logo nudged 4 px", v(), {"codes": {"UNREQUESTED_CHANGE"}, "edit": "nudge_logo"}),
        "H06": ("proof exported as a JPEG, nothing changed", v(), {"decision": APPROVE, "edit": "jpeg"}),
        "H07": ("milk is bold, model doesn't notice", v(), {"decision": APPROVE, "slip": "no_bold"}),
        "H08": ("licence number one digit off", v(licence_no="Lic. No. 10099988877767"), {"codes": {"COPY_MISMATCH"}}),
    },
}


def edit(img: Image.Image, kind: str | None) -> Image.Image:
    if kind == "banner":
        px = img.load()
        for y in range(0, 110):
            for x in range(gen.W):
                if px[x, y] == (196, 30, 58):
                    px[x, y] = (176, 40, 70)
    elif kind == "nudge_logo":
        logo = img.crop((30, 15, 320, 95))
        img.paste((196, 30, 58), (30, 15, 320, 95))
        img.paste(logo, (34, 15))
    elif kind == "jpeg":
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    return img


def reading(val: dict, boxes: dict, slip: str | None) -> ArtworkReading:
    fields = [TextField(field=k, text=val[k], box=boxes[k]) for k in FD]
    code = val["ean13"]
    if slip == "barcode_digit":
        code = code[:5] + str((int(code[5]) + 3) % 10) + code[6:]
    return ArtworkReading(fields=fields, ingredients_bold_words=[] if slip == "no_bold" else sorted(val["bold"]),
                          nutrition=[NutritionRow(name=k, value=x) for k, x in val["nutrition"].items()],
                          nutrition_box=boxes["nutrition"], symbols=["veg_mark"] if val["veg_mark"] else [],
                          barcode_digits=code, barcode_box=boxes["ean13"])


def judge(res, expect):
    codes = {f.code for f in res.findings}
    problems = []
    if "decision" in expect and res.decision != expect["decision"]:
        problems.append(f"{res.decision}, expected {expect['decision']} ({', '.join(sorted(codes)) or 'no findings'})")
    if "codes" in expect:
        if res.decision != RETURN:
            problems.append("approved in error")
        miss = expect["codes"] - codes
        extra = codes - expect["codes"] - {"UNREQUESTED_CHANGE"} if "UNREQUESTED_CHANGE" not in expect["codes"] else codes - expect["codes"]
        if miss:
            problems.append("missed " + ", ".join(sorted(miss)))
        if extra:
            problems.append("extra " + ", ".join(sorted(extra)))
    return problems


def main(sets=("dev", "held_out")) -> int:
    work = Path(tempfile.mkdtemp(prefix="proof_eval_"))
    prev_img, _ = gen.artwork(V1)
    prev = work / "v1_approved.png"
    prev_img.save(prev)
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
    for s in sets:
        rows = []
        for name, (why, val, expect) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and ('slip' in v[2]))}, 3).items():
            img, boxes = gen.artwork(val)
            img = edit(img, expect.get("edit"))
            png = work / f"{name}.png"
            img.save(png)
            try:
                rd = meter.assess(png, f"Artwork proof for SKU {DECK['sku']}.").assessment if meter else reading(val, boxes, expect.get("slip"))
            except live.ModelFailed as e:
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            res = proof(png, prev, DECK, RULES, rd)
            problems = judge(res, expect)
            got = f"{res.decision}: " + (", ".join(sorted({f.code for f in res.findings})) or "no findings")
            rows.append((name, why, got, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{got}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    shutil.rmtree(work, ignore_errors=True)
    lines = ["# Packaging artwork proofing scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means the decision is right and every expected finding is raised with nothing extra. "
              "In cases where a field changed, an UNREQUESTED_CHANGE alongside is allowed. The held-out set was written "
              "and committed with the dev set before any tuning and is never used to tune.", ""]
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
