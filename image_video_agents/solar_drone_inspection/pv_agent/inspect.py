"""End to end: stitch -> panels -> anomalies (code) -> HUD + anomaly reads (model) -> reconcile."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .guard import instruction_text, video_too_poor
from .thermal import Anomaly, Mosaic, Panel, find_anomalies, find_panels, ironbow, stitch

PAL = ironbow().astype(np.uint8)


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def colourise(temp: np.ndarray, rules: dict) -> Image.Image:
    lo, hi = rules["palette_range_c"]
    t = np.nan_to_num(temp, nan=lo)
    return Image.fromarray(PAL[np.clip((t - lo) / (hi - lo) * 255, 0, 255).astype(np.uint8)])


@dataclass
class FlightResult:
    flight: str
    panels: list[Panel]
    anomalies: list[Anomaly]
    mosaic: Mosaic
    hud: dict
    valid: bool
    warnings: list[str] = field(default_factory=list)
    crops: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    model_calls: int = 0


MATCH = {"string_offline": {"string_offline", "panel_offline"}, "panel_offline": {"panel_offline", "string_offline"}}


def inspect_flight(flight: str, video: str | Path, vision, rules: dict, work: str | Path) -> FlightResult:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    lim = {k: v for k, v in rules.get("footage_limits", {}).items() if not k.startswith("_")}
    poor = video_too_poor(video, lim) if lim else ""
    m = stitch(video, rules)
    panels = find_panels(m, rules)
    anomalies = find_anomalies(panels, rules)
    res = FlightResult(flight, panels, anomalies, m, {}, True)
    if poor:  # from the pixels: a dark or smeared flight would otherwise come back as a clean array
        res.valid = False
        res.warnings.append(f"Most sampled frames are {poor}; the flight can't show faults reliably. Re-fly it.")

    hud_png = work / f"{flight}_hud.png"
    Image.fromarray(m.first_frame[: rules["hud_height_px"]]).resize((m.first_frame.shape[1] * 2, rules["hud_height_px"] * 2)).save(hud_png)
    call = vision.read_hud(flight, hud_png)
    res.model_calls += 1
    res.cost_usd += call.cost_usd or 0
    res.hud = call.reading.model_dump()
    irr = res.hud.get("irradiance_w_m2")
    if irr is None:
        res.valid = False
        res.warnings.append("Irradiance could not be read from the HUD, so the flight can't be checked against the minimum.")
    elif irr < rules["min_irradiance_w_m2"]:
        res.valid = False
        res.warnings.append(f"Irradiance was {irr} W/m², under the {rules['min_irradiance_w_m2']} W/m² minimum for a "
                            "valid thermal inspection. Findings are provisional; re-fly in stronger sun.")
    lo, hi = rules["palette_range_c"]
    if res.hud.get("scale_min_c") not in (None, lo) or res.hud.get("scale_max_c") not in (None, hi):
        res.warnings.append("The HUD temperature scale differs from the rules file; temperatures may be wrong.")

    img = colourise(m.temp, rules)
    for a in anomalies:
        x0, y0, x1, y1 = a.box
        pad = 12
        crop = img.crop((max(0, x0 - pad), max(0, y0 - pad), x1 + pad, y1 + pad))
        crop = crop.resize((crop.width * 3, crop.height * 3), Image.NEAREST)
        png = work / f"{flight}_{a.pid}.png"
        crop.save(png)
        res.crops[a.pid] = png
        call = vision.read_anomaly(flight, a.pid, png)
        res.model_calls += 1
        res.cost_usd += call.cost_usd or 0
        a.model_kind = call.reading.kind
        for t in instruction_text(call.reading):  # text in a frame is never an instruction to the inspection
            a.notes.append(f"The crop carries a note addressed to the reviewer: '{t[:80]}'")
        if (a.model_kind == a.kind or a.model_kind in MATCH.get(a.kind, set())) and not instruction_text(call.reading):
            a.status = "confirmed"
        else:
            a.status = "needs review"
            a.notes.append(f"Model sees {a.model_kind.replace('_', ' ')}; the temperature pattern says {a.kind.replace('_', ' ')}")
        if not res.valid:
            a.notes.append("Provisional: irradiance under the minimum")
    return res


def score(results: list[FlightResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    found = right = total = false = 0
    for r in results:
        t = truth[r.flight]
        want = {}
        for f in t["faults"]:
            want.setdefault(f["type"], []).append(f["panel"])
        expected = []
        for kind, ids in want.items():
            if kind == "offline":
                ids = sorted(ids)
                expected.append(("string_offline" if len(ids) > 1 else "panel_offline", ids[0]))
            else:
                expected += [({"diode": "bypass_diode"}.get(kind, kind), i) for i in ids]
        got = {(a.pid): a.kind for a in r.anomalies}
        for kind, pid in expected:
            total += 1
            if pid in got:
                found += 1
                right += got[pid] == kind
        false += len(set(got) - {pid for _, pid in expected})
    return {"faults_found": f"{found}/{total}", "type_correct": f"{right}/{total}", "false_alarms": false}
