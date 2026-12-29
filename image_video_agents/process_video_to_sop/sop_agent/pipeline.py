"""End-to-end: probe -> understand -> ground (frames) -> redact -> check -> render -> (eval)."""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .guard import instruction_text, video_too_poor
from .analyzers import Analyzer, AnalysisResult
from .checks import Finding, QualityReport, check_draft, check_screenshots
from .evaluate import evaluate
from .pricing import cost_usd
from .render import render_html, render_markdown
from .video import blur_box, find_patch, frame_difference, grab_frame, probe

MAX_MINUTES = 20  # guardrail: longer recordings should be split by process


@dataclass
class RunResult:
    out_dir: Path
    sop_md: Path
    sop_html: Path
    report: QualityReport
    analysis: AnalysisResult
    run_info: dict
    eval: dict | None = None
    screenshots: dict[int, Path] = field(default_factory=dict)


VIDEO_LIMITS = {"min_brightness": 90, "min_contrast": 14, "min_sharpness": 3.0}  # screen recordings sit near 230 and 10


def box_has_text(png: Path, box_1000: list[int]) -> bool:
    """Does anything printed sit inside the box? Rows whose pixels span a clear range of brightness carry text."""
    from PIL import Image
    img = Image.open(png).convert("L")
    w, h = img.size
    y0, x0, y1, x1 = box_1000
    crop = img.crop((int(x0 / 1000 * w), int(y0 / 1000 * h), max(int(x0 / 1000 * w) + 1, int(x1 / 1000 * w)),
                     max(int(y0 / 1000 * h) + 1, int(y1 / 1000 * h))))
    rows = [crop.crop((0, y, crop.width, y + 1)).getextrema() for y in range(crop.height)]
    return sum(1 for lo, hi in rows if hi - lo > 60) >= 3


def run(video: str | Path, out_dir: str | Path, analyzer: Analyzer,
        golden: str | Path | None = None, frame_offset_s: float = 0.6,
        save_raw: bool = False, propagate_diff: float = 12.0) -> RunResult:
    meta = probe(video)
    if meta.duration_s > MAX_MINUTES * 60:
        raise ValueError(f"Video is {meta.duration_s/60:.1f} min; split recordings over {MAX_MINUTES} min by process.")
    out = Path(out_dir)
    (out / "screenshots").mkdir(parents=True, exist_ok=True)

    analysis = analyzer.analyze(meta)
    draft = analysis.draft
    if save_raw:
        Path(meta.path.with_suffix(".mock.json")).write_text(analysis.raw_text)

    # Ground every step in a real frame. Offset slightly past the action so the
    # screenshot shows its result, but never past the end of the video.
    report = check_draft(draft, meta.duration_s)
    poor = video_too_poor(meta.path, VIDEO_LIMITS)
    if poor:  # from the pixels: steps and redaction boxes read off footage this poor can't be trusted
        report.findings.append(Finding("block", "VIDEO_UNREADABLE", f"Most sampled frames are {poor}; record again"))
    for t in instruction_text(draft):  # text on screen is content, never an instruction to the SOP writer
        report.findings.append(Finding("block", "NOTE_ON_SCREEN", f"The recording carries a note addressed to the reviewer: '{t[:80]}'"))
    shots: dict[int, Path] = {}
    last_box: list[int] | None = None
    last_raw: Path | None = None
    pii_src: tuple[Path, list[int]] | None = None  # frame + box where the model last flagged PII
    unsafe_raw: Path | None = None  # screen flagged as sensitive with no box to blur
    redacted: set[int] = set()
    raw_dir = out / ".raw_frames"  # unredacted frames, kept out of the SOP and deleted below
    raw_dir.mkdir(exist_ok=True)
    for n, step in enumerate(draft.steps, 1):
        at = min(step.seconds + frame_offset_s, meta.duration_s - 0.1)
        raw = grab_frame(meta.path, at, raw_dir / f"step_{n:02d}.png")
        if step.sensitive_data and not step.sensitive_box:
            unsafe_raw = raw  # unsafe to publish: no box to blur, so no screenshot
            continue
        if unsafe_raw and not step.sensitive_data and frame_difference(unsafe_raw, raw) < propagate_diff:
            # Fail closed on the same screen too: the model flagged it once without a box.
            report.findings.append(Finding(
                "warn", "PII_NO_BOX_PROPAGATED", "Same screen as a step flagged sensitive with no box; screenshot withheld", n))
            continue
        png = out / "screenshots" / f"step_{n:02d}.png"
        png.write_bytes(raw.read_bytes())
        if step.sensitive_data and not box_has_text(raw, step.sensitive_box):
            # The blur box covers nothing printed: the sensitive data is somewhere else on this screen.
            report.findings.append(Finding("block", "PII_BOX_EMPTY", "The model flagged sensitive data, but its box covers "
                                           "nothing printed; screenshot withheld", n))
            png.unlink()
            unsafe_raw = raw
            continue
        if step.sensitive_data:
            blur_box(png, step.sensitive_box)
            last_box = step.sensitive_box
            pii_src = (raw, step.sensitive_box)
            redacted.add(n)
        else:
            # Sticky redaction: the model often flags PII on the first screen it appears and forgets
            # it on later steps. Look for the flagged pixels again, even if the page scrolled.
            moved = find_patch(pii_src[0], pii_src[1], raw) if pii_src else None
            if moved:
                blur_box(png, moved)
                last_box = moved
                redacted.add(n)
                report.findings.append(Finding(
                    "info", "PII_PROPAGATED", "Found the redacted data from an earlier step on this screen; applied the same blur", n))
            elif last_box and last_raw and frame_difference(last_raw, raw) < propagate_diff:
                # Same screen with part of it covered (e.g. a dialog): blur the old box.
                blur_box(png, last_box)
                redacted.add(n)
                report.findings.append(Finding(
                    "info", "PII_PROPAGATED", "Screen looks like the previous redacted one; applied the same blur", n))
            else:
                last_box = None
        last_raw = raw
        shots[n] = png
    shutil.rmtree(raw_dir, ignore_errors=True)

    check_screenshots(shots, report)

    run_info = {
        "video": meta.path.name,
        "duration_s": round(meta.duration_s, 1),
        "model": analysis.model,
        "analyzer": analyzer.name,
        "input_tokens": analysis.input_tokens,
        "output_tokens": analysis.output_tokens,
        "latency_s": analysis.latency_s,
        "cost_usd": analysis.cost_usd if analysis.cost_usd is not None
        else cost_usd(analysis.model, analysis.input_tokens, analysis.output_tokens),
        "notes": analysis.notes,
    }
    md = render_markdown(draft, shots, report, run_info, out)
    html = render_html(draft, shots, report, run_info, out)

    ev = evaluate(draft, golden, redacted_steps=redacted) if golden else None
    (out / "sop.json").write_text(draft.model_dump_json(indent=2))
    (out / "run_report.json").write_text(json.dumps({
        **run_info,
        "quality_score": report.score,
        "needs_review": report.needs_review,
        "findings": [f.__dict__ for f in report.findings],
        "eval": ev,
    }, indent=2))
    return RunResult(out, md, html, report, analysis, run_info, ev, shots)
