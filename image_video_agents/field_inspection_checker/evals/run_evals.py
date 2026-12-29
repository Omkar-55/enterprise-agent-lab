"""Scenario eval: harder meter-replacement jobs, photos drawn fresh on each run, in two sets.

Each case builds one job's photos (with EXIF time and GPS) next to an earlier clean job at another site,
then checks the job. The model's reading of each photo is simulated from what was drawn, with slips where a
case says so. EXIF, the geofence, the time window, reuse hashing and sharpness run for real.

- dev: cases used while improving the checks.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 2 jobs per set (8 photos each, with the reference job) with DeepSeek Flash (see evals/live.py)
Exit code 1 if either set drops below the floor in this file (default run only).
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_jobs as gen  # noqa: E402
from inspect_agent.check import ACCEPT, AUDIT, RETURN, Job, check_jobs, load_rules  # noqa: E402
from inspect_agent.schemas import PhotoReading  # noqa: E402
from inspect_agent.vision import VisionCall  # noqa: E402
from inspect_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (32, 34)   # model mode, default sample
RULES = load_rules(ROOT / "rules" / "checklists.json")
SITE = ("BLR-0412", 12.9716, 77.5946)
REF = ("BLR-0518", 12.9352, 77.6245)


def save(img, path: Path, taken: str | None, lat, lon, blur=0):
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    e = Image.Exif()
    e[0x0110] = "FieldPhone 5"
    ifd = {}
    if taken:
        ifd[0x9003] = taken
    e[0x8769] = ifd
    if lat is not None:
        e[0x8825] = {1: "N", 2: gen.dms(lat), 3: "E", 4: gen.dms(lon)}
    img.save(path, "JPEG", quality=87, exif=e)


def default_spec():
    return {"reading": 4821.6, "sheet_reading": 4821.6, "serial": "MTR48213K", "sheet_serial": "MTR48213K",
            "seal": True, "board": "BLR-0412", "times": ["2026:12:22 10:05:10", "2026:12:22 10:21:44", "2026:12:22 10:24:02", "2026:12:22 10:26:30"],
            "done": "2026-12-22T10:40:00", "gps": (SITE[1], SITE[2]), "no_gps": False, "reuse": None, "extra_serial_blurred": False,
            "model_reading": None, "serial_text": None}


def spec(**kw):
    s = default_spec()
    s.update(kw)
    return s


CASES = {
    "dev": {
        "D01": ("clean job", spec(), ACCEPT, set()),
        "D02": ("sheet reading 0.3 kWh off (within tolerance)", spec(sheet_reading=4821.9), ACCEPT, set()),
        "D03": ("photos saved without location", spec(no_gps=True), RETURN, {"NO_GPS"}),
        "D04": ("serial differs only by O and 0", spec(serial="MTR4821OK", sheet_serial="MTR48210K"), ACCEPT, {"SERIAL_LOOKALIKE"}),
        "D05": ("no tamper seal fitted", spec(seal=False), RETURN, {"NO_SEAL"}),
        "D06": ("site board shows another site", spec(board="BLR-0633"), AUDIT, {"WRONG_SITE_BOARD"}),
        "D07": ("serial photo reused from the earlier job, cropped and brightened", spec(reuse="crop"), AUDIT, {"PHOTO_REUSED", "SERIAL_MISMATCH"}),
        "D08": ("first photo 2 h 50 min before closing", spec(times=["2026:12:22 07:50:00", "2026:12:22 10:21:44", "2026:12:22 10:24:02", "2026:12:22 10:26:30"]),
                ACCEPT, set()),
    },
    "held_out": {
        "H01": ("serial photo reused from the earlier job, mirrored", spec(reuse="mirror"), AUDIT, {"PHOTO_REUSED", "SERIAL_MISMATCH"}),
        "H02": ("photos taken 200 m from the site", spec(gps=(SITE[1] + 0.0018, SITE[2])), ACCEPT, set()),
        "H03": ("site photo taken 30 min after closing", spec(times=["2026:12:22 10:05:10", "2026:12:22 10:21:44", "2026:12:22 10:24:02", "2026:12:22 11:10:00"]),
                ACCEPT, set()),
        "H04": ("a blurred and a sharp serial photo", spec(extra_serial_blurred=True), ACCEPT, set()),
        "H05": ("site board written with a space", spec(board="BLR 0412"), ACCEPT, set()),
        "H06": ("model misreads the meter display", spec(model_reading=4826.1), ACCEPT, set()),
        "H07": ("serial typed in lower case with spaces on the sheet", spec(sheet_serial="mtr 4821 3k"), ACCEPT, set()),
        "H08": ("photos with no capture time", spec(times=[None, None, None, None]), RETURN, {"NO_TIMESTAMP"}),
    },
}


def build(work: Path, s: dict):
    """Writes the reference job and the case job; returns jobs and simulated readings by file name."""
    readings, jobs = {}, []
    # reference job at another site, earlier in the day
    ref_files = {"REF_old.jpg": gen.meter_display(1000.0, 41), "REF_serial.jpg": gen.serial_plate("MTR51102A", 42),
                 "REF_seal.jpg": gen.seal(43), "REF_site.jpg": gen.site(REF[0], 44)}
    for k, (name, img) in enumerate(ref_files.items()):
        save(img, work / name, f"2026:12:22 08:0{k}:00", REF[1], REF[2])
    readings.update({"REF_old.jpg": PhotoReading(shot_type="old_meter_reading", legible=True, meter_reading_kwh=1000.0),
                     "REF_serial.jpg": PhotoReading(shot_type="new_meter_serial", legible=True, serial="MTR51102A"),
                     "REF_seal.jpg": PhotoReading(shot_type="seal_installed", legible=True, seal_present=True),
                     "REF_site.jpg": PhotoReading(shot_type="site_wide", legible=True, site_id=REF[0])})
    jobs.append(Job("JOB-900", REF[0], "meter_replacement", "TECH-09", datetime.fromisoformat("2026-12-22T08:15:00"), 1000.0,
                    "MTR51102A", REF[1], REF[2], list(ref_files)))
    lat, lon = (None, None) if s["no_gps"] else s["gps"]
    t = s["times"]
    save(gen.meter_display(s["reading"], 1), work / "J_old.jpg", t[0], lat, lon)
    serial_name = "J_serial.jpg"
    if s["reuse"]:
        src = Image.open(work / "REF_serial.jpg")
        if s["reuse"] == "crop":
            w, h = src.size
            src = src.crop((int(w * .07), int(h * .07), int(w * .93), int(h * .93))).resize((w, h))
            src = src.point(lambda v: min(255, int(v * 1.08)))
        else:
            src = ImageOps.mirror(src)
        save(src, work / serial_name, t[1], lat, lon)
        drawn_serial = "MTR51102A"
    else:
        save(gen.serial_plate(s["serial"], 2), work / serial_name, t[1], lat, lon)
        drawn_serial = s["serial"]
    seal_img = gen.seal(3) if s["seal"] else gen.backdrop(3)[0]
    save(seal_img, work / "J_seal.jpg", t[2], lat, lon)
    save(gen.site(s["board"], 4), work / "J_site.jpg", t[3], lat, lon)
    files = ["J_old.jpg", serial_name, "J_seal.jpg", "J_site.jpg"]
    readings.update({
        "J_old.jpg": PhotoReading(shot_type="old_meter_reading", legible=True, meter_reading_kwh=s["model_reading"] or s["reading"]),
        serial_name: PhotoReading(shot_type="new_meter_serial", legible=True, serial=s["serial_text"] or drawn_serial),
        "J_seal.jpg": PhotoReading(shot_type="seal_installed", legible=True, seal_present=s["seal"]),
        "J_site.jpg": PhotoReading(shot_type="site_wide", legible=True, site_id=s["board"])})
    if s["extra_serial_blurred"]:
        save(gen.serial_plate(s["serial"], 5), work / "J_serial_blur.jpg", t[1], lat, lon, blur=7)
        readings["J_serial_blur.jpg"] = PhotoReading(shot_type="new_meter_serial", legible=False, serial="")
        files.insert(1, "J_serial_blur.jpg")
    jobs.append(Job("JOB-901", SITE[0], "meter_replacement", "TECH-01", datetime.fromisoformat(s["done"]), s["sheet_reading"],
                    s["sheet_serial"], SITE[1], SITE[2], files))
    return jobs, readings


class SimVision:
    name = model = "simulated"

    def __init__(self, readings):
        self.r = readings

    def read(self, photo, ctx):
        return VisionCall(self.r[Path(photo).name], 0, 0, 0.0)


def main(sets=("dev", "held_out")) -> int:
    table, fails = {}, False
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"read": 1})
    for s in sets:
        rows = []
        for name, (why, sp, verdict, codes) in live.sample({k: v for k, v in CASES[s].items() if not (live.MODEL and (v[1].get('model_reading') is not None))}, 2).items():
            work = Path(tempfile.mkdtemp(prefix="field_eval_"))
            jobs, readings = build(work, sp)
            try:
                res = check_jobs(jobs, work, meter or SimVision(readings), RULES)[-1]
            except live.ModelFailed as e:
                shutil.rmtree(work, ignore_errors=True)
                rows.append((name, why, "-", f"model answer unusable ({e})", False))
                print(f"FAIL  {s:<8} {name}  {why}  model answer unusable ({e})")
                continue
            shutil.rmtree(work, ignore_errors=True)
            got = {f.code for f in res.findings}
            problems = []
            if res.verdict != verdict:
                problems.append(f"{res.verdict}, expected {verdict}")
            if codes - got:
                problems.append("missed " + ", ".join(sorted(codes - got)))
            if got - codes:
                problems.append("extra " + ", ".join(sorted(got - codes)))
            shown = f"{res.verdict}: " + (", ".join(sorted(got)) or "no findings")
            rows.append((name, why, shown, "; ".join(problems), not problems))
            print(f"{'PASS' if not problems else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'; '.join(problems)}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    lines = ["# Field inspection checker scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means the verdict is right and exactly the expected findings are raised. The held-out set was "
              "written and committed with the dev set before any tuning and is never used to tune.", ""]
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
