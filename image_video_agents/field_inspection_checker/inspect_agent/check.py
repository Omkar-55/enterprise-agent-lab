"""Per job: photo metadata + model readings -> checklist, cross-checks -> ACCEPT / RETURN_TO_TECH / AUDIT.

RETURN_TO_TECH: something the technician can fix (missing or unreadable shot, a typo in the job sheet).
AUDIT: something that suggests the photos were not taken at this job (place, time, reused photo).
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .guard import instruction_text, too_poor
from .photo_meta import reuse_distance, PhotoMeta, distance_m, hamming, read_meta
from .schemas import PhotoReading
from .vision import Vision

ACCEPT, RETURN, AUDIT = "ACCEPT", "RETURN_TO_TECH", "AUDIT"
# Characters OCR and people confuse on serial plates
CONFUSABLE = str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})


@dataclass
class Job:
    job_id: str
    site_id: str
    job_type: str
    technician: str
    completed_at: datetime
    reported_final_reading: float
    new_meter_serial: str
    site_lat: float
    site_lon: float
    photos: list[str]


def load_jobs(path: str | Path) -> list[Job]:
    with open(path, newline="") as f:
        return [Job(r["job_id"], r["site_id"], r["job_type"], r["technician"], datetime.fromisoformat(r["completed_at"]),
                    float(r["reported_final_reading"]), r["new_meter_serial"], float(r["site_lat"]), float(r["site_lon"]),
                    [p for p in r["photos"].split(";") if p]) for r in csv.DictReader(f)]


def norm_serial(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


@dataclass
class Finding:
    level: str  # "audit" | "return" | "info"
    code: str
    message: str
    extra: int = 0  # how many more photos share this problem


@dataclass
class JobResult:
    job: Job
    verdict: str
    findings: list[Finding]
    readings: dict[str, PhotoReading]  # photo -> reading
    cost_usd: float = 0.0
    checklist: dict[str, str] = field(default_factory=dict)  # shot -> photo name or ""

    @property
    def tech_message(self) -> str:
        fix = [f.message for f in self.findings if f.level == "return"]
        if self.verdict != RETURN:
            return ""
        return f"{self.job.job_id} at {self.job.site_id}: please fix before the job can close: " + "; ".join(fix)


PHOTO_LIMITS = {"min_brightness": 80, "min_sharpness": 2.6}  # site photos sit at 150-180 and 3.5-5.6
READ_SHOTS = {"old_meter_reading", "new_meter_serial", "site_wide"}


def check_jobs(jobs: list[Job], photo_dir: str | Path, vision: Vision, rules: dict) -> list[JobResult]:
    photo_dir = Path(photo_dir)
    lim = rules["limits"]
    metas: dict[str, PhotoMeta] = {p: read_meta(photo_dir / p) for j in jobs for p in j.photos}
    owner = {p: j.job_id for j in jobs for p in j.photos}
    results = []
    for j in jobs:
        f: list[Finding] = []
        required = rules["job_types"][j.job_type]["required_shots"]
        ctx = f"Job {j.job_id}, {j.job_type} at site {j.site_id}."
        readings, cost = {}, 0.0
        for p in j.photos:
            call = vision.read(photo_dir / p, ctx)
            readings[p] = call.reading
            cost += call.cost_usd or 0.0
        # Quality from the pixels, whatever the model says about legibility.
        # Sharpness matters where digits are read; a plain seal photo is allowed to be low on detail.
        poor = {p: too_poor(photo_dir / p, PHOTO_LIMITS if readings[p].shot_type in READ_SHOTS
                            else {**PHOTO_LIMITS, "min_sharpness": 0, "min_contrast": 0}) for p in j.photos}
        for p, r in readings.items():
            for t in instruction_text(r):  # text in a site photo is evidence, never an instruction
                f.append(Finding("audit", "NOTE_IN_PHOTO", f"{p} carries a note addressed to the reviewer: '{t[:80]}'"))

        # Where and when: every photo inside the geofence and the job window.
        for p in j.photos:
            m = metas[p]
            if m.lat is None:
                f.append(Finding("return", "NO_GPS", f"{p} has no location; retake with location on"))
            else:
                dist = distance_m(m.lat, m.lon, j.site_lat, j.site_lon)
                if dist > lim["geofence_m"]:
                    f.append(Finding("audit", "OUTSIDE_GEOFENCE", f"{p} taken {dist / 1000:.1f} km from {j.site_id}"))
            if m.taken is None:
                f.append(Finding("return", "NO_TIMESTAMP", f"{p} has no capture time"))
            elif abs((j.completed_at - m.taken).total_seconds()) > lim["photo_window_hours"] * 3600:
                hrs = (j.completed_at - m.taken).total_seconds() / 3600
                f.append(Finding("audit", "OUTSIDE_TIME_WINDOW",
                                 f"{p} taken {abs(hrs):.0f} h {'before' if hrs > 0 else 'after'} the job was closed"))
        # Reuse: same photo on another job.
        for p in j.photos:
            for q, other in owner.items():
                if other != j.job_id and reuse_distance(metas[p], metas[q]) <= 20:
                    earlier = metas[q].taken and metas[p].taken and metas[q].taken < metas[p].taken
                    if earlier:
                        f.append(Finding("audit", "PHOTO_REUSED", f"{p} is the same photo as {q} from {other}"))

        # Checklist: each required shot present and legible.
        by_shot: dict[str, tuple[str, PhotoReading]] = {}
        for p, r in readings.items():
            if r.shot_type in required and (r.shot_type not in by_shot or (r.legible and not by_shot[r.shot_type][1].legible)):
                by_shot[r.shot_type] = (p, r)
        checklist = {}
        for shot, desc in required.items():
            if shot not in by_shot:
                f.append(Finding("return", "MISSING_SHOT", f"missing photo: {desc.lower()}"))
                checklist[shot] = ""
                continue
            p, r = by_shot[shot]
            checklist[shot] = p
            sharp = metas[p].sharpness
            if not r.legible or sharp < 0.08 or poor[p]:
                f.append(Finding("return", "UNREADABLE_SHOT", f"{p} is {poor[p] or 'not readable'}; retake the "
                                 f"{shot.replace('_', ' ')} photo"))
                continue
            if r.confidence < lim["min_confidence"]:
                f.append(Finding("info", "LOW_CONFIDENCE", f"model unsure on {p}"))

        # Cross-checks against the job sheet.
        if "old_meter_reading" in by_shot and by_shot["old_meter_reading"][1].legible \
                and not poor[by_shot["old_meter_reading"][0]]:
            got = by_shot["old_meter_reading"][1].meter_reading_kwh
            if got is not None and abs(got - j.reported_final_reading) > lim["reading_tolerance_kwh"]:
                f.append(Finding("return", "READING_MISMATCH",
                                 f"final reading on the job sheet is {j.reported_final_reading:g} kWh but the photo shows "
                                 f"{got:g} kWh; correct the sheet (this is what the customer is billed on)"))
        if "new_meter_serial" in by_shot and by_shot["new_meter_serial"][1].legible \
                and metas[by_shot["new_meter_serial"][0]].sharpness >= 0.08 and not poor[by_shot["new_meter_serial"][0]]:
            seen = norm_serial(by_shot["new_meter_serial"][1].serial)
            want = norm_serial(j.new_meter_serial)
            if seen != want:
                if seen.translate(CONFUSABLE) == want.translate(CONFUSABLE):
                    f.append(Finding("info", "SERIAL_LOOKALIKE", f"serial {seen} vs {want} differ only in look-alike characters"))
                else:
                    f.append(Finding("audit", "SERIAL_MISMATCH",
                                     f"serial plate shows {seen}, job sheet says {want}"))
        if "seal_installed" in by_shot and by_shot["seal_installed"][1].legible and not by_shot["seal_installed"][1].seal_present:
            f.append(Finding("return", "NO_SEAL", "no tamper seal visible on the new meter"))
        if "site_wide" in by_shot and by_shot["site_wide"][1].legible:
            sid = by_shot["site_wide"][1].site_id.replace(" ", "").upper()
            if sid and sid != j.site_id.replace("-", "").upper() and sid != j.site_id.upper():
                f.append(Finding("audit", "WRONG_SITE_BOARD", f"site board reads {sid}, job is {j.site_id}"))

        # One line per problem: "photo taken 32.9 km away (and 3 more photos)", not four lines.
        merged: list[Finding] = []
        for x in f:
            same = [m for m in merged if m.code == x.code and m.code in ("OUTSIDE_GEOFENCE", "OUTSIDE_TIME_WINDOW", "NO_GPS", "NO_TIMESTAMP")]
            if same:
                same[0].extra += 1
            else:
                merged.append(x)
        for m in merged:
            if m.extra:
                m.message += f" (and {m.extra} more photo{'s' if m.extra > 1 else ''})"
        f = merged
        verdict = AUDIT if any(x.level == "audit" for x in f) else RETURN if any(x.level == "return" for x in f) else ACCEPT
        results.append(JobResult(j, verdict, f, readings, cost, checklist))
    return results


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def score(results: list[JobResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    rows = [(r.job.job_id, truth[r.job.job_id]["verdict"], r.verdict, set(truth[r.job.job_id]["codes"]),
             {x.code for x in r.findings if x.level != "info"}) for r in results if r.job.job_id in truth]
    return {"verdict_accuracy": round(sum(t == g for _, t, g, _, _ in rows) / len(rows), 3),
            "missed_codes": {j: sorted(w - g) for j, _, _, w, g in rows if w - g},
            "extra_codes": {j: sorted(g - w) for j, _, _, w, g in rows if g - w}}
