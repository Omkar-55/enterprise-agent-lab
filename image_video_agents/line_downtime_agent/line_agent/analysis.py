"""Rules in code: count units at the photo-eye, find stops, decide each stop's cause from pixel evidence,
and compute OEE. The model only reads the HMI text and fault code; it never decides a number here."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .guard import instruction_text
from .signals import ClipSignals


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


@dataclass
class Stop:
    start: float
    end: float
    cause: str                    # decided in code
    evidence: dict
    planned: bool = False
    model_cause: str | None = None
    hmi_text: str = ""
    fault_code: str = ""
    status: str = "code only"     # confirmed / needs review / code only
    notes: list[str] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return round(self.end - self.start, 1)


@dataclass
class LineResult:
    clip: str
    duration_s: float
    unit_times: list[float]
    stops: list[Stop]
    slow: list[tuple[float, float, float]]   # (start, end, speed ratio)
    oee: dict
    frames_for_review: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    model_calls: int = 0
    warnings: list[str] = field(default_factory=list)


def count_units(sig: ClipSignals, gate_x: float, max_hidden_frames: int = 20) -> list[float]:
    """A unit counts when a tracked carton's centre crosses the photo-eye line.

    Cartons are tracked across frames, and a track survives up to `max_hidden_frames` unseen, so a carton
    that a passer-by hides while it crosses the line is still counted when it reappears. A centre matches
    the nearest track upstream of it that could have got there at the belt's measured speed.
    """
    times: list[float] = []
    tracks: list[list[float]] = []   # [x, frame index last seen]
    belt_cum = [0.0]
    for f in sig.frames[1:]:
        belt_cum.append(belt_cum[-1] + f.belt_px_per_frame)
    for i, f in enumerate(sig.frames):
        tracks = [t for t in tracks if i - t[1] <= max_hidden_frames]
        used: set[int] = set()
        for c in sorted(f.cartons, reverse=True):
            best = None
            for k, (x, seen) in enumerate(tracks):
                if k in used or x > c + 3:
                    continue
                # partial occlusion moves a visible centre a little, so allow more slack the longer it was hidden
                reach = belt_cum[i] - belt_cum[int(seen)] + 12 + 6 * (i - int(seen))
                if c - x <= reach and (best is None or x > tracks[best][0]):
                    best = k
            if best is None:
                tracks.append([c, i])
                used.add(len(tracks) - 1)
                continue
            if tracks[best][0] < gate_x <= c:
                times.append(f.t)
            tracks[best] = [c, i]
            used.add(best)
    return times


def find_stops(units: list[float], duration: float, rules: dict) -> list[tuple[float, float]]:
    ideal, k = rules["ideal_cycle_s"], rules["stop_gap_cycles"]
    marks = [-ideal] + units + [duration]  # a clip that starts stopped is a stop from 0 s
    return [(round(a + ideal, 1), round(b, 1)) for a, b in zip(marks, marks[1:]) if b - a > k * ideal]


def stationary_on_moving_belt(sig: ClipSignals, i: int, rules: dict, hold_frames: int = 15) -> bool:
    """True if some carton upstream of the photo-eye has not moved for `hold_frames` while the belt runs."""
    if i < hold_frames:
        return False
    lo, hi = rules["camera"]["upstream_x"]
    window = sig.frames[i - hold_frames:i + 1]
    if sum(f.belt_px_per_frame >= 1.5 for f in window) < 0.8 * len(window):
        return False
    for c in sig.frames[i].cartons:
        if lo <= c < hi and all(any(abs(c - p) <= 1.5 for p in f.cartons) for f in window):
            return True
    return False


def classify(sig: ClipSignals, start: float, end: float, rules: dict) -> tuple[str, dict]:
    idx = [i for i, f in enumerate(sig.frames) if start <= f.t < end]
    if not idx:
        return "unknown", {}
    fs = [sig.frames[i] for i in idx]
    lo, hi = rules["camera"]["upstream_x"]
    moving = sum(f.belt_px_per_frame >= 1.5 for f in fs) / len(fs)
    lamp = Counter(f.lamp for f in fs).most_common(1)[0][0]
    jam = sum(stationary_on_moving_belt(sig, i, rules) for i in idx) / len(idx)
    empty = sum(not any(lo <= c < hi for c in f.cartons) for f in fs) / len(fs)
    rated = rules["rated_belt_speed_px_s"] / sig.meta.fps
    speed = sum(f.belt_px_per_frame for f in fs) / len(fs) / rated
    ev = {"belt_moving": round(moving, 2), "belt_speed": round(speed, 2), "lamp": lamp, "stuck_carton": round(jam, 2),
          "belt_empty": round(empty, 2)}
    c = rules["causes"]
    if moving < 0.5:
        return c["belt_stopped"].get(lamp, "short_stop"), ev
    if jam >= c["jam_min_fraction"]:
        return "jam", ev
    if empty >= c["starved_min_fraction"]:
        return "starved", ev
    return "unknown", ev


def slow_running(sig: ClipSignals, stops: list[tuple[float, float]], rules: dict) -> list[tuple[float, float, float]]:
    rated = rules["rated_belt_speed_px_s"] / sig.meta.fps
    out, run = [], []
    for f in sig.frames:
        in_stop = any(a <= f.t < b for a, b in stops)
        ratio = f.belt_px_per_frame / rated
        if not in_stop and 0.1 < ratio < rules["slow_speed_ratio"]:
            run.append((f.t, ratio))
        else:
            if run and run[-1][0] - run[0][0] >= rules["slow_min_s"]:
                out.append((run[0][0], run[-1][0], round(sum(r for _, r in run) / len(run), 2)))
            run = []
    if run and run[-1][0] - run[0][0] >= rules["slow_min_s"]:
        out.append((run[0][0], run[-1][0], round(sum(r for _, r in run) / len(run), 2)))
    return out


def oee(duration: float, units: list[float], stops: list[Stop], rules: dict) -> dict:
    planned = sum(s.seconds for s in stops if s.planned)
    down = sum(s.seconds for s in stops if not s.planned)
    ppt = max(duration - planned, 1e-6)
    run = max(ppt - down, 1e-6)
    a = run / ppt
    p = min(1.0, len(units) * rules["ideal_cycle_s"] / run)
    return {"planned_production_s": round(ppt, 1), "run_s": round(run, 1), "downtime_s": round(down, 1),
            "planned_stop_s": round(planned, 1), "units": len(units),
            "availability": round(a, 3), "performance": round(p, 3), "quality": None, "oee_ap": round(a * p, 3)}


def analyse(clip: str, sig: ClipSignals, rules: dict) -> LineResult:
    units = count_units(sig, rules["camera"]["gate_x"])
    windows = find_stops(units, sig.meta.duration_s, rules)
    stops = []
    for a, b in windows:
        # Look from the last good carton, not from when the stop is counted: the cause starts there.
        cause, ev = classify(sig, a - rules["ideal_cycle_s"], b, rules)
        if cause == "unknown" and ev["belt_moving"] >= 0.8 and ev["belt_speed"] < rules["slow_speed_ratio"]:
            continue  # cartons kept moving on a slow belt: that is a speed loss, not a stop
        stops.append(Stop(a, b, cause, ev, planned=cause in rules["planned_causes"]))
    slow = slow_running(sig, [(s.start, s.end) for s in stops], rules)
    res = LineResult(clip, round(sig.meta.duration_s, 1), units, stops, slow, oee(sig.meta.duration_s, units, stops, rules))
    seen = sum(bool(f.cartons) for f in sig.frames) / max(1, len(sig.frames))
    if seen < 0.05:
        res.warnings.append("No cartons recognised in this clip. If the line was running, the carton colour in "
                            "rules/line_rules.json does not match these boxes (a new SKU?); counts and causes are not reliable.")
        for s in stops:
            s.status = "needs review"
    return res


def reconcile(stop: Stop, reading, rules: dict) -> None:
    """Compare the model's reading of the stop frames with the code's decision."""
    stop.model_cause, stop.hmi_text = reading.cause, reading.hmi_text
    code = (reading.fault_code or "").strip().upper()
    bad_code = False
    if code:
        if code in rules["fault_codes"]:
            stop.fault_code = code
        else:
            bad_code = True
            stop.notes.append(f"Model read fault code {code}, which is not in the plant's code list")
    hmi = (reading.hmi_text or "").upper()
    if stop.cause == "short_stop" and stop.evidence.get("lamp") == "off":
        # The stack light is dark, so the belt stopping is all the pixels know. A known fault code or a
        # changeover on the HMI is better evidence than "no reason shown".
        if stop.fault_code and "FAULT" in hmi:
            stop.cause = "breakdown"
        elif "CHANGEOVER" in hmi:
            stop.cause, stop.planned = "planned_stop", True
        if stop.cause != "short_stop":
            stop.notes.append("Stack light not lit while the belt was stopped; cause taken from the HMI. Check the lamp")
    if stop.cause == "breakdown" and not stop.fault_code:
        stop.notes.append("Breakdown with no readable fault code; ask the line lead")
    # A fault code means a machine fault, which lights the stack light red. A code read while the pixels show the
    # lamp green is the model's word against the lamp: a person checks before it goes in the maintenance log.
    lamp_conflict = bool(stop.fault_code) and stop.evidence.get("lamp") == "green"
    if lamp_conflict:
        stop.notes.append(f"Model read fault {stop.fault_code} on the HMI, but the stack light is green in the frames")
    notes_to_us = instruction_text(reading)
    if notes_to_us:
        stop.notes.append(f"The frames carry a note addressed to the reviewer: '{notes_to_us[0][:80]}'")
    if bad_code or lamp_conflict or notes_to_us:
        stop.status = "needs review"
    elif reading.cause == stop.cause:
        stop.status = "confirmed"
    elif stop.cause == "unknown" and reading.cause != "unknown":
        stop.status = "needs review"
        stop.notes.append(f"Pixels could not tell the cause; the model suggests {reading.cause}")
    else:
        stop.status = "needs review"
        stop.notes.append(f"Model says {reading.cause}, pixel evidence says {stop.cause}")


def score(results: list[LineResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    unit_err, found, right, total, false_stops = 0, 0, 0, 0, 0
    for r in results:
        t = truth[r.clip]
        unit_err += abs(len(r.unit_times) - t["units"])
        matched = set()
        for ts in t["stops"]:
            total += 1
            for k, s in enumerate(r.stops):
                ov = min(s.end, ts["end"]) - max(s.start, ts["start"])
                if ov >= 0.5 * (ts["end"] - ts["start"]):
                    found += 1
                    matched.add(k)
                    right += s.cause == ts["cause"]
                    break
        false_stops += len(r.stops) - len(matched)
    return {"unit_count_error": unit_err, "stops_found": f"{found}/{total}", "cause_correct": f"{right}/{total}",
            "false_stops": false_stops}


def check_clip(clip: str, video: str | Path, vision, rules: dict, work: str | Path) -> LineResult:
    """Pixels first, then one model call per stop (two frames) to read the HMI and fault code."""
    from .signals import grab_frame, read_clip

    sig = read_clip(video, rules)
    res = analyse(clip, sig, rules)
    work = Path(work)
    for k, s in enumerate(res.stops, 1):
        first = s.start - rules["ideal_cycle_s"] + 1.5
        mid = (first + s.end) / 2
        pngs = [grab_frame(video, min(t, res.duration_s - 0.2), work / f"{clip}_stop{k}_{i}.png") for i, t in enumerate((first, mid))]
        call = vision.read_stop(clip, s.start, pngs)
        res.model_calls += 1
        res.cost_usd += call.cost_usd or 0.0
        reconcile(s, call.reading, rules)
        if res.warnings:
            s.status = "needs review"
        res.frames_for_review[k] = pngs
    res.oee = oee(sig.meta.duration_s, res.unit_times, res.stops, rules)  # causes may have changed
    return res
