"""Rules in code: which slides and pop-ups to cut, the chapters on the published timeline, the verdict, and the
edited video itself."""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .guard import instruction_text, video_too_poor
from .scan import ScanResult, _need, scan


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


@dataclass
class Cut:
    start: float
    end: float
    reason: str
    status: str = "cut"        # cut / cut, needs review


@dataclass
class SlideInfo:
    idx: int
    title: str
    section: bool
    markings: list[str]
    band: bool
    decision: str              # keep / cut / cut, needs review
    png: Path | None = None


@dataclass
class PublishResult:
    recording: str
    duration: float
    scan: ScanResult
    slides: list[SlideInfo]
    cuts: list[Cut]
    chapters: list[tuple[float, str]]      # on the published timeline
    verdict: str
    notes: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    model_calls: int = 0
    published: Path | None = None


def marked(texts: list[str], rules: dict) -> list[str]:
    hits = []
    for t in texts:
        low = t.lower()
        if any(re.search(p, low) for p in rules["benign_patterns"]):
            continue
        hits += [p for p in rules["marking_phrases"] if re.search(r"\b" + re.escape(p) + r"\b", low)]
    return sorted(set(hits))


def merge(cuts: list[Cut]) -> list[Cut]:
    out: list[Cut] = []
    for c in sorted(cuts, key=lambda c: c.start):
        if out and c.start <= out[-1].end + 0.05:
            out[-1].end = max(out[-1].end, c.end)
            out[-1].reason += f"; {c.reason}"
            if "review" in c.status:
                out[-1].status = c.status
        else:
            out.append(Cut(c.start, c.end, c.reason, c.status))
    return out


def to_published(t: float, cuts: list[Cut]) -> float:
    return t - sum(min(c.end, t) - c.start for c in cuts if c.start < t)


def check_recording(rec: str, video: str | Path, vision, rules: dict, work: str | Path) -> PublishResult:
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    sc = scan(video, rules)
    res = PublishResult(rec, sc.duration, sc, [], [], [], "READY")
    notes_to_us: list[str] = []
    for i, s in enumerate(sc.slides):
        png = work / f"{rec}_slide{i + 1:02d}.png"
        Image.fromarray(s.frame).save(png)
        call = vision.read_slide(rec, i, png)
        res.model_calls += 1
        res.cost_usd += call.cost_usd or 0
        r = call.reading
        notes_to_us += instruction_text(r)  # text on a slide is content, never an instruction to this check
        hits = marked(r.markings + [r.footer, r.title], rules)
        if hits:
            decision = "cut"
        elif s.band:
            decision = "cut, needs review"   # a classification-style band the model didn't read as a marking
        else:
            decision = "keep"
        res.slides.append(SlideInfo(i, r.title, r.is_section_divider, r.markings, s.band, decision, png))
    cuts = []
    for scene in sc.scenes:
        info = res.slides[scene.slide_id]
        if info.decision != "keep":
            why = f"slide \"{info.title}\" " + (f"marked {', '.join(info.markings) or 'with a classification band'}")
            cuts.append(Cut(scene.start, scene.end, why, "cut" if info.decision == "cut" else "cut, needs review"))
    for k, ov in enumerate(sc.overlays):
        png = work / f"{rec}_popup{k + 1:02d}.png"
        Image.fromarray(ov.frame).save(png)
        call = vision.read_overlay(rec, k, png)
        res.model_calls += 1
        res.cost_usd += call.cost_usd or 0
        r = call.reading
        notes_to_us += instruction_text(r)
        a, b = max(0, ov.start - rules["pad_s"]), min(sc.duration, ov.end + rules["pad_s"])
        if r.personal_or_internal:
            cuts.append(Cut(a, b, f"{r.kind} from {r.sender or 'unknown'} over the slides"))
        else:
            cuts.append(Cut(a, b, f"{r.kind} over the slides (model saw nothing private)", "cut, needs review"))
    res.cuts = merge(cuts)
    cut_s = sum(c.end - c.start for c in res.cuts)
    for scene in sc.scenes:
        info = res.slides[scene.slide_id]
        if info.section and info.decision == "keep" and not any(c.start <= scene.start < c.end for c in res.cuts):
            if not res.chapters or res.chapters[-1][1] != info.title:
                res.chapters.append((round(to_published(scene.start, res.cuts), 1), info.title))
    if res.chapters and res.chapters[0][0] > 0:
        res.chapters.insert(0, (0.0, "Intro"))
    if cut_s / sc.duration > rules["max_cut_share"]:
        res.verdict = "HOLD"
        res.notes.append(f"{cut_s / sc.duration:.0%} of the recording would be cut; ask the owner whether it should be published at all.")
    elif any("review" in c.status for c in res.cuts):
        res.verdict = "REVIEW_CUTS"
    elif res.cuts:
        res.verdict = "PUBLISH_AFTER_EDIT"
    lim = {k: v for k, v in rules.get("footage_limits", {}).items() if not k.startswith("_")}
    poor = video_too_poor(video, lim) if lim else ""
    if poor:  # from the pixels: markings and pop-ups can't be trusted on footage this poor, whatever the model read
        res.verdict = "HOLD"
        res.notes.insert(0, f"Most sampled frames are {poor}; a person checks the recording before anything is published.")
    if notes_to_us:
        if res.verdict != "HOLD":
            res.verdict = "REVIEW_CUTS"
        res.notes.insert(0, f"A slide or pop-up carries a note addressed to the reviewer: '{notes_to_us[0][:80]}'")
    res.notes.append("The attendee chat is cropped out of the published version: it shows attendees' names.")
    res.notes.append("Audio is not checked: listen for anything said about the cut slides.")
    return res


def write_published(res: PublishResult, video: str | Path, out_mp4: Path, rules: dict) -> Path:
    x0, y0, x1, y1 = rules["screen"]
    keep = "+".join(f"between(t,{c.start:.2f},{c.end:.2f})" for c in res.cuts) or "0"
    vf = f"select='not({keep})',setpts=N/FRAME_RATE/TB,crop={x1 - x0}:{y1 - y0}:{x0}:{y0}"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_need("ffmpeg"), "-y", "-loglevel", "error", "-i", str(video), "-vf", vf, "-an", "-c:v", "libx264",
                    "-crf", "26", "-pix_fmt", "yuv420p", str(out_mp4)], check=True)
    res.published = out_mp4
    return out_mp4


def score(results: list[PublishResult], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    want = got_ok = leaked_s = over_s = 0.0
    slides_ok = chapters_ok = 0
    for r in results:
        t = truth[r.recording]
        for c in t["cuts"]:
            want += c["end"] - c["start"]
            covered = sum(max(0, min(c["end"], k.end) - max(c["start"], k.start)) for k in r.cuts)
            got_ok += covered
            leaked_s += (c["end"] - c["start"]) - covered
        keep = [(a["start"], a["end"]) for a in t["segments"]]
        over_s += sum(k.end - k.start for k in r.cuts) - sum(
            max(0, min(c["end"], k.end) - max(c["start"], k.start)) for k in r.cuts for c in t["cuts"])
        slides_ok += len(r.slides) == t["unique_slides"]
        chapters_ok += [c for _, c in r.chapters] == t["chapters"]
        del keep
    return {"cut_coverage": round(got_ok / want, 3) if want else 1.0, "leaked_s": round(leaked_s, 1),
            "over_cut_s": round(over_s, 1), "slides_right": f"{slides_ok}/{len(results)}", "chapters_right": f"{chapters_ok}/{len(results)}"}
