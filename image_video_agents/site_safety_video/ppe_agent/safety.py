"""Track people across sampled frames, apply the site's rules per zone, and turn frames into incidents.

The model only says where people are and what they wear. Zones come from the camera's config, the
hi-vis vest is cross-checked against the pixels, PPE breaches must last `ppe_min_seconds` (so one
misread frame isn't a breach), and a pedestrian in the forklift lane with a forklift present is
reported from the first frame.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .guard import too_poor
from .schemas import FrameReading, PersonSeen
from .video import ClipMeta, probe, sample_frames
from .vision import Vision

CLEAR, COACHING, INCIDENT = "CLEAR", "COACHING", "INCIDENT"
REVIEW = "REVIEW_FOOTAGE"  # the footage itself can't be trusted: a person watches it


@dataclass
class Incident:
    clip: str
    code: str
    severity: str
    person: int
    start_s: float
    end_s: float
    zone: str
    text: str
    snapshot_t: float
    snapshot_box: list[int]

    @property
    def seconds(self) -> float:
        """Time between the first and last sampled frame that showed it."""
        return round(self.end_s - self.start_s, 1)


@dataclass
class ClipResult:
    clip: str
    meta: ClipMeta
    frames: list[tuple[float, Path]]
    readings: dict[float, FrameReading]
    tracks: dict[float, list[tuple[int, PersonSeen]]]
    incidents: list[Incident] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    flags: list[str] = field(default_factory=list)  # reasons a person must watch the clip

    @property
    def verdict(self) -> str:
        if any(i.severity == "high" for i in self.incidents):
            return INCIDENT
        if self.flags:
            return REVIEW
        return COACHING if self.incidents else CLEAR


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def in_zone(point: tuple[float, float], zone: list[int]) -> bool:
    y, x = point
    return zone[0] <= y <= zone[2] and zone[1] <= x <= zone[3]


def feet(box: list[int]) -> tuple[float, float]:
    return box[2], (box[1] + box[3]) / 2


def centre(box: list[int]) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def body_in_band(box: list[int], zone: list[int], min_overlap: float = 0.25) -> bool:
    """For a lane: enough of the body overlaps it, and the body's centre is within the lane's length.

    The feet alone are brittle here: someone half inside the lane, feet just past the line, is in it."""
    y0, x0, y1, x1 = box
    overlap = max(0, min(y1, zone[2]) - max(y0, zone[0]))
    cx = (x0 + x1) / 2
    return y1 > y0 and overlap / (y1 - y0) >= min_overlap and zone[1] <= cx <= zone[3]


def hivis_fraction(png: Path, box: list[int], spec: dict) -> float:
    """Share of the torso band (25-70% down the body box) in hi-vis colour, judged by hue and saturation so
    that a vest still counts in dim footage."""
    img = Image.open(png).convert("HSV")
    w, h = img.size
    y0, x0, y1, x1 = box
    top = y0 + (y1 - y0) * 0.25
    bot = y0 + (y1 - y0) * 0.70
    crop = img.crop((int(x0 / 1000 * w), int(top / 1000 * h), int(x1 / 1000 * w), int(bot / 1000 * h)))
    raw = crop.tobytes()  # H, S, V triplets on 0-255; avoids getdata, which newer Pillow deprecates
    n = len(raw) // 3
    if not n:
        return 0.0
    h0, h1 = (d / 360 * 255 for d in spec["hue_deg"])
    smin, vmin = spec["min_saturation"] * 255, spec["min_value"] * 255
    hit = sum(1 for i in range(0, n * 3, 3) if h0 <= raw[i] <= h1 and raw[i + 1] >= smin and raw[i + 2] >= vmin)
    return hit / n


def paint_fraction(png: Path, zone: list[int], spec: dict) -> float:
    """Share of a zone in the forklifts' paint colour, by hue and saturation."""
    img = Image.open(png).convert("HSV")
    w, h = img.size
    y0, x0, y1, x1 = zone
    raw = img.crop((int(x0 / 1000 * w), int(y0 / 1000 * h), int(x1 / 1000 * w), int(y1 / 1000 * h))).tobytes()
    n = len(raw) // 3
    if not n:
        return 0.0
    h0, h1 = (d / 360 * 255 for d in spec["hue_deg"])
    smin, vmin = spec["min_saturation"] * 255, spec["min_value"] * 255
    return sum(1 for i in range(0, n * 3, 3) if h0 <= raw[i] <= h1 and raw[i + 1] >= smin and raw[i + 2] >= vmin) / n


def track(readings: dict[float, FrameReading], max_jump: float) -> dict[float, list[tuple[int, PersonSeen]]]:
    """Greedy nearest-centre tracking between consecutive frames. Track numbers are not identities."""
    out: dict[float, list[tuple[int, PersonSeen]]] = {}
    last: dict[int, tuple[float, float]] = {}
    nxt = 1
    for t in sorted(readings):
        cur, used = [], set()
        for p in readings[t].people:
            c = centre(p.box)
            best = min(((tid, (c[0] - lc[0]) ** 2 + (c[1] - lc[1]) ** 2) for tid, lc in last.items() if tid not in used),
                       key=lambda x: x[1], default=None)
            if best and best[1] <= max_jump ** 2:
                tid = best[0]
            else:
                tid, nxt = nxt, nxt + 1
            used.add(tid)
            cur.append((tid, p))
        last = {tid: centre(p.box) for tid, p in cur}
        out[t] = cur
    return out


def _runs(times: list[float], step: float, gap: int = 0) -> list[tuple[float, float]]:
    """Consecutive sampled times grouped into runs; `gap` missing frames inside a run are allowed."""
    runs, start, prev = [], None, None
    for t in times:
        if start is None:
            start = prev = t
        elif t - prev > step * (gap + 1) + 1e-6:
            runs.append((start, prev))
            start = t
        prev = t
    if start is not None:
        runs.append((start, prev))
    return runs


def check_clip(clip: str, video: str | Path, vision: Vision, rules: dict, work: str | Path) -> ClipResult:
    meta = probe(video)
    step = rules["sample_every_s"]
    frames = sample_frames(meta, step, Path(work) / clip)
    zones = rules["cameras"][clip]["zones"]
    readings, cost = {}, 0.0
    for t, png in frames:
        call = vision.read_frame(clip, t, png)
        readings[t] = call.reading
        cost += call.cost_usd or 0.0
    tracks = track(readings, rules["track_max_jump"])
    png_at = dict(frames)
    res = ClipResult(clip, meta, frames, readings, tracks, cost_usd=cost)
    # Footage quality from the pixels: a model can report an empty, safe dock in a frame it can't really see.
    if "footage_limits" in rules and frames:
        lim = {k: v for k, v in rules["footage_limits"].items() if not k.startswith("_")}
        poor = [r for r in (too_poor(png, lim) for _, png in frames) if r]
        if len(poor) > len(frames) / 2:
            res.flags.append(f"{len(poor)} of {len(frames)} frames are {poor[len(poor) // 2]}; a person watches the clip")
    # A forklift in the lane, from its paint colour, when the model saw none.
    paint = rules.get("forklift_paint")
    lane = zones.get("forklift_lane")
    seen_by_pixels = {}
    if paint and lane:
        for t, png in frames:
            if readings[t].forklift is None and paint_fraction(png, lane, paint) >= paint["min_fraction"]:
                seen_by_pixels[t] = lane
        if seen_by_pixels:
            res.notes.append(f"the model saw no forklift in {len(seen_by_pixels)} frame(s) where the pixels show one in "
                             "the lane: counted as present")

    breaches: dict[tuple[str, int], list[tuple[float, list[int]]]] = {}
    overruled = vest_overruled = 0
    for t, people in tracks.items():
        fl = readings[t].forklift or seen_by_pixels.get(t)
        for tid, p in people:
            for rule in rules["rules"]:
                zone = zones[rule["zone"]]
                inside = body_in_band(p.box, zone) if rule.get("match") == "body_overlap" else in_zone(feet(p.box), zone)
                if not inside:
                    continue
                broken = False
                if rule["requires"] == "vest" and p.vest and \
                        hivis_fraction(png_at[t], p.box, rules["hivis"]) < rules["hivis"]["min_fraction"] / 3:
                    broken = True  # the model says vest, the pixels show no hi-vis on the torso: trust the pixels
                    vest_overruled += 1
                elif rule["requires"] == "vest" and not p.vest:
                    frac = hivis_fraction(png_at[t], p.box, rules["hivis"])
                    if frac >= rules["hivis"]["min_fraction"]:
                        overruled += 1  # the pixels show a hi-vis torso: don't report a breach on one signal
                    else:
                        broken = True
                elif rule["requires"] == "hard_hat" and not p.hard_hat:
                    broken = True
                elif rule["requires"] == "no_forklift" and fl and in_zone(centre(fl), zones["forklift_lane"]):
                    broken = True
                if broken:
                    breaches.setdefault((rule["code"], tid), []).append((t, p.box))
    if vest_overruled:
        res.notes.append(f"{vest_overruled} frame(s) where the model saw a vest but the pixels show no hi-vis: counted")
    if overruled:
        res.notes.append(f"{overruled} frame(s) where the model saw no vest but the pixels show hi-vis: not counted")

    by_code = {r["code"]: r for r in rules["rules"]}
    for (code, tid), hits in breaches.items():
        rule = by_code[code]
        boxes = dict(hits)
        for s, e in _runs([t for t, _ in hits], step, rule.get("merge_gap_frames", 0)):
            if rule["severity"] != "high" and e - s < rules["ppe_min_seconds"]:
                res.notes.append(f"{code} for person {tid} at {s:.0f}s was seen for under {rules['ppe_min_seconds']} s: "
                                 "ignored as a likely misread or a moment")
                continue
            mid = min(boxes, key=lambda t: abs(t - (s + e) / 2)) if s != e else s
            mid = mid if s <= mid <= e else s
            res.incidents.append(Incident(clip, code, rule["severity"], tid, s, e, rule["zone"], rule["text"],
                                          mid, boxes[mid]))
    res.incidents.sort(key=lambda i: (i.severity != "high", i.start_s))
    return res


def score(results: list[ClipResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    by = {r.clip: r for r in results}
    verdict_ok = sum(by[c].verdict == t["verdict"] for c, t in truth.items())
    want = [(c, i["code"], i["start_s"], i["end_s"]) for c, t in truth.items() for i in t["incidents"]]
    got = [(i.clip, i.code, i.start_s, i.end_s) for r in results for i in r.incidents]
    found = [w for w in want if any(g[0] == w[0] and g[1] == w[1] and abs(g[2] - w[2]) <= 1 and abs(g[3] - w[3]) <= 1
                                    for g in got)]
    return {"verdict_accuracy": round(verdict_ok / len(truth), 3),
            "incident_recall": round(len(found) / len(want), 3) if want else None,
            "false_incidents": len(got) - len(found),
            "missed_high_severity": [w for w in want if w not in found and w[1] == "PEDESTRIAN_IN_FORKLIFT_LANE"]}
