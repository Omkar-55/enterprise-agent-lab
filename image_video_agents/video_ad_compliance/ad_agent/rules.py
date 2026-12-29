"""Compliance rules in code. The model only transcribes; every pass or fail is decided here."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from .guard import instruction_text, video_too_poor
from .schemas import AdReading
from .video import ink_height_pct, VideoMeta, grab_frame, text_contrast

NUMBER_CLAIM = re.compile(r"(\d+(\.\d+)?\s*%)|(\brs\.?\s*\d)|(₹\s*\d)|(\d+\s*x\b)", re.I)
# a % is a performance claim only next to words like these; "0% entry load" or "1.2% expense ratio" are fees
RETURN_WORDS = re.compile(r"\b(returns?|growth|grow|grew|cagr|yield|gains?|p\.?a\.?|a year|per year|annual(ly|ised|ized)?)\b", re.I)


@dataclass
class Issue:
    severity: str  # "fail" | "warn"
    rule: str
    message: str
    at_s: float | None = None
    box: list[int] = field(default_factory=list)


@dataclass
class Report:
    video: str
    channel: str
    duration_s: float
    issues: list[Issue]
    disclaimer_seconds: float
    frames_checked: int

    @property
    def verdict(self) -> str:
        return "FIX_REQUIRED" if any(i.severity == "fail" for i in self.issues) else "PASS"


def load_rules(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9%*^#₹ ]+", " ", t.lower()).replace("  ", " ")


def aspect_label(w: int, h: int) -> str:
    f = Fraction(w, h).limit_denominator(20)
    return f"{f.numerator}:{f.denominator}"


VIDEO_LIMITS = {"min_brightness": 40, "min_sharpness": 1.5}  # dark brand colours are fine; a crushed or smeared render isn't


def check(meta: VideoMeta, reading: AdReading, rules: dict, channel: str) -> Report:
    issues: list[Issue] = []
    spec = rules["channels"][channel]

    # 1. Platform spec, from ffprobe.
    ar = aspect_label(meta.width, meta.height)
    if ar not in spec["aspect_ratios"]:
        issues.append(Issue("fail", "ASPECT_RATIO", f"Video is {ar} ({meta.width}x{meta.height}); {channel} needs "
                                                    f"{' or '.join(spec['aspect_ratios'])}"))
    if meta.duration_s > spec["max_duration_s"] + 0.05:
        issues.append(Issue("fail", "TOO_LONG", f"{meta.duration_s:.1f}s; {channel} allows {spec['max_duration_s']}s"))
    if meta.height < spec["min_height_px"]:
        issues.append(Issue("warn", "LOW_RESOLUTION", f"{meta.height}px tall; {channel} recommends {spec['min_height_px']}px"))

    poor = video_too_poor(meta.path, VIDEO_LIMITS) if meta.path.exists() else ""
    if poor:  # measured from the frames: a model can read the text it expects into a dark or soft render
        issues.append(Issue("fail", "VIDEO_UNREADABLE", f"Most sampled frames are {poor}; review the master file"))
    for t in instruction_text(reading):  # text in an ad is content to check, never an instruction to the checker
        issues.append(Issue("fail", "NOTE_IN_VIDEO", f"The video carries a note addressed to the reviewer: '{t[:80]}'"))
    frames = sorted(reading.frames, key=lambda f: f.t_s)
    # Each key frame stands for the time until the next one (unchanged frames were dropped).
    spans = [(f, f.t_s, (frames[i + 1].t_s if i + 1 < len(frames) else meta.duration_s)) for i, f in enumerate(frames)]

    # 2. Mandatory disclaimer: present, long enough, big enough.
    disc = rules["mandatory_disclaimer"]
    words = [w.lower() for w in disc["match_words"]]
    on_screen, heights, first_seen = 0.0, [], None
    for f, t0, t1 in spans:
        hits = [x for x in f.texts if all(w in _norm(x.text) for w in words)]
        if hits:
            on_screen += t1 - t0
            first_seen = t0 if first_seen is None else first_seen
            heights += [(x.line_height / 10, x.box, t0) for x in hits]
    if first_seen is None:
        issues.append(Issue("fail", "DISCLAIMER_MISSING", f"Mandatory disclaimer not found: \"{disc['text']}\""))
    else:
        if on_screen + 1e-6 < disc["min_seconds_on_screen"]:
            issues.append(Issue("fail", "DISCLAIMER_TOO_SHORT",
                                f"Disclaimer on screen ~{on_screen:.1f}s; needs {disc['min_seconds_on_screen']}s",
                                first_seen, heights[0][1]))
        small = min(heights, key=lambda x: x[0])
        if small[0] < disc["min_text_height_pct"]:
            issues.append(Issue("fail", "DISCLAIMER_TOO_SMALL",
                                f"Disclaimer text is {small[0]:.1f}% of frame height; needs {disc['min_text_height_pct']}%",
                                small[2], small[1]))
        # Measured from the pixels: the right size is no use if it can't be read against the background.
        if disc.get("min_contrast") and meta.path.exists() and heights[0][1]:
            import tempfile
            png = grab_frame(meta.path, min(heights[0][2] + 0.2, meta.duration_s - 0.05),
                             Path(tempfile.mkdtemp(prefix="ad_contrast_")) / "f.png")
            ratio = text_contrast(png, heights[0][1])
            png.unlink(missing_ok=True)
            if ratio < disc["min_contrast"]:
                issues.append(Issue("fail", "DISCLAIMER_LOW_CONTRAST",
                                    f"Disclaimer contrast is {ratio}:1 against its background; needs "
                                    f"{disc['min_contrast']}:1", heights[0][2], heights[0][1]))

    # 2b. The model's small print, checked against the pixels: is there ink where it says, and is it as tall as it
    #     says? A model can read a disclaimer or a footnote that isn't on screen, or overstate its size.
    if meta.path.exists():
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="ad_ink_"))
        checked = 0
        for f, t0, t1 in spans:
            for x in f.texts:
                small_print = x.kind in ("disclaimer", "footnote") or all(w in _norm(x.text) for w in words)
                if not small_print or len(x.box) != 4 or checked >= 12:
                    continue
                checked += 1
                png = grab_frame(meta.path, min((t0 + t1) / 2, meta.duration_s - 0.05), tmp / f"i{checked}.png")
                seen = ink_height_pct(png, x.box)
                if seen == 0:
                    issues.append(Issue("fail", "TEXT_NOT_SEEN", f"Model reads \"{x.text[:40]}\" here, but nothing is "
                                                                 "printed in that spot", t0, x.box))
                elif x.line_height and seen < 0.6 * x.line_height / 10:
                    issues.append(Issue("fail", "TEXT_SMALLER_THAN_READ",
                                        f"\"{x.text[:40]}\" measures {seen:.1f}% of frame height in the pixels; the "
                                        f"model read {x.line_height / 10:.1f}%", t0, x.box))
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    # 3. Banned claims and number claims without a footnote.
    markers = rules["footnote_markers"]
    for f, t0, _ in spans:
        footnotes = [x for x in f.texts if x.kind == "footnote" or x.text.strip()[:1] in markers]
        for x in f.texts:
            if x.kind == "disclaimer":
                continue
            low = _norm(x.text)
            for b in rules["banned_claims"]:
                pat = re.escape(b.lower())
                pat = pat[:-1] + "s?" if pat.endswith("s") else pat + "s?"  # "assured return" and "assured returns"
                if re.search(r"\b" + pat + r"\b", low.replace("-", " ")) or \
                        re.search(r"\b" + pat + r"\b", low):
                    issues.append(Issue("fail", "BANNED_CLAIM", f"\"{x.text}\" uses banned wording \"{b}\"", t0, x.box))
                    break
            # A return or performance figure (a % in a claim) must carry a footnote marker, and the
            # footnote must be on screen. Prices like "Rs 500/month" are facts, not performance claims.
            if rules.get("number_claim_needs_footnote") and x.kind in ("claim", "headline") and "%" in x.text \
                    and NUMBER_CLAIM.search(x.text) and RETURN_WORDS.search(x.text):
                has_marker = any(m in x.text for m in markers)
                if not has_marker:
                    issues.append(Issue("fail", "CLAIM_WITHOUT_FOOTNOTE",
                                        f"\"{x.text}\" states a return with no footnote marker", t0, x.box))
                elif has_marker and not footnotes:
                    issues.append(Issue("fail", "FOOTNOTE_MISSING",
                                        f"\"{x.text}\" has a marker but no footnote on screen", t0, x.box))

    # 4. End card: brand logo in the last N seconds.
    n = rules["end_card"]["logo_in_last_s"]
    if not any(f.logo_visible and t1 > meta.duration_s - n for f, _, t1 in spans):
        issues.append(Issue("fail", "NO_END_CARD_LOGO", f"Logo not visible in the last {n}s"))
    if not any(f.logo_visible for f in frames):
        issues.append(Issue("warn", "NO_LOGO", "Logo never visible"))

    # De-duplicate the same rule on consecutive frames: keep the first occurrence.
    seen, unique = set(), []
    for i in issues:
        key = (i.rule, i.message.split(" at ")[0])
        if key not in seen:
            seen.add(key)
            unique.append(i)
    return Report(meta.path.name, channel, meta.duration_s, unique, round(on_screen, 1), len(frames))


def score_against_truth(reports: list[Report], truth_path: str | Path) -> dict:
    truth = json.loads(Path(truth_path).read_text())
    tp = fp = fn = 0
    detail = {}
    for r in reports:
        want = set(truth.get(r.video, []))
        got = {i.rule for i in r.issues if i.severity == "fail"}
        tp, fp, fn = tp + len(want & got), fp + len(got - want), fn + len(want - got)
        detail[r.video] = {"missed": sorted(want - got), "extra": sorted(got - want)}
    return {"precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None, "per_video": detail}
