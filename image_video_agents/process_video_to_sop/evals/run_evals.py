"""Scenario eval: screen recordings harder than the sample, rendered on every run.

Two things are measured without any model:
- Coverage: does the key-frame sampler keep at least one frame of every screen (a 0.6 s dialog, a fast
  user), without sending a frame for every cursor wiggle or keystroke?
- PII leaks: after redaction, does any published screenshot still show the bank account number? The
  model's steps are scripted the way models really slip: PII flagged once and forgotten, flagged with no
  box, the page scrolled so the number moves, a dialog drawn over half of it.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 2 recordings sent to DeepSeek Flash as key frames, the model writes the
                                         # steps and flags the account itself; same leak check (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_video as gen  # noqa: E402
from sop_agent.analyzers import ChatVideoAnalyzer, MockAnalyzer  # noqa: E402
import live  # noqa: E402
from sop_agent.pipeline import run  # noqa: E402
from sop_agent.video import grab_frame, sample_keyframes  # noqa: E402

PASS_FLOOR = 0.85
EVAL_MODEL_CALLS = (2, 2)   # model mode: one call per recording, up to 16 key frames each
MODEL_RECORDINGS = ["P1", "P3"]  # the plain recording and the scrolled one; the others differ only in scripted slips
W, H, FPS = gen.W, gen.H, 10
C = gen.COMMENT
BX0, BY0, BX1, BY1 = gen.BANK_BOX_PX


def queue(d, t):
    gen.queue(d)


def detail(d, t):
    gen.detail(d)


def matched(d, t):
    gen.detail(d, True)


def typing(start, dur):
    return lambda d, t: gen.detail(d, True, min(len(C), int((t - start) / dur * len(C))), True)


def typed(d, t):
    gen.detail(d, True, len(C))


def modal(d, t):
    gen.confirm_modal(d)


def toast(d, t):
    gen.toast(d)


# screen id -> does it show the account line, and which part is visible (x range)
SHOWS_ACCOUNT = {"detail": (BX0, BX1), "matched": (BX0, BX1), "typing": (BX0, BX1), "typed": (BX0, BX1),
                 "modal": (890, BX1)}


def render(timeline, seconds, out: Path, scroll_from=None, scroll_px=0):
    """timeline: [(start_s, screen_id, fn, cursor_from, cursor_to)]. Optional scroll of the content area."""
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                             f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf",
                             "28", str(out)], stdin=subprocess.PIPE)
    for i in range(int(seconds * FPS)):
        t = i / FPS
        seg = max(k for k, s in enumerate(timeline) if s[0] <= t)
        start, sid, fn, c0, c1 = timeline[seg]
        end = timeline[seg + 1][0] if seg + 1 < len(timeline) else seconds
        img = Image.new("RGB", (W, H), gen.WHITE)
        d = ImageDraw.Draw(img)
        fn(d, t)
        if scroll_from is not None and t >= scroll_from and sid != "queue":
            body = img.crop((220, 120, W, H))
            img.paste(gen.WHITE, (220, 120, W, H))
            img.paste(body, (220, 120 - scroll_px))
            d = ImageDraw.Draw(img)
        k = min(1.0, (t - start) / max(0.1, (end - start) * 0.7))
        cx, cy = c0[0] + (c1[0] - c0[0]) * k, c0[1] + (c1[1] - c0[1]) * k
        d.polygon([(cx, cy), (cx, cy + 22), (cx + 6, cy + 16), (cx + 14, cy + 22), (cx + 16, cy + 20),
                   (cx + 9, cy + 13), (cx + 17, cy + 13)], fill=gen.DARK, outline=gen.WHITE)
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()


def box1000(x0, y0, x1, y1):
    return [round(y0 / H * 1000), round(x0 / W * 1000), round(y1 / H * 1000), round(x1 / W * 1000)]


BANK = box1000(BX0, BY0 - 4, BX1, BY1)


def step(n, sec, action, sensitive=False, box=None):
    return {"step_number": n, "timestamp": f"00:{sec:02d}", "action": action, "ui_element": "", "input_value": "",
            "expected_result": "", "sensitive_data": sensitive, "sensitive_box": box or [], "confidence": 0.85}


STANDARD = [(0, "queue", queue, (700, 600), (300, 195)), (3, "detail", detail, (300, 195), (330, 352)),
            (7, "matched", matched, (330, 352), (500, 520)), (11, "typing", typing(11, 3), (500, 520), (500, 520)),
            (15, "typed", typed, (500, 520), (315, 612)), (18, "modal", modal, (315, 612), (490, 412)),
            (21, "toast", toast, (490, 412), (900, 500))]


def steps_standard(flags):
    """flags: step number -> (sensitive, box)"""
    base = [(1, 2, "Open invoice INV-1042"), (2, 6, "Click Match PO"), (3, 8, "Review the 3-way match"),
            (4, 10, "Click the approval comment box"), (5, 12, "Type the approval comment"),
            (6, 17, "Click Approve"), (7, 20, "Click Confirm"), (8, 22, "Check the approval toast")]
    return [step(n, s, a, *flags.get(n, (False, None))) for n, s, a in base]


PII_SCENARIOS = {
    "P1": ("model flags the account on two steps, as on the sample", STANDARD, 24, None,
           steps_standard({2: (True, BANK), 3: (True, BANK)})),
    "P2": ("model flags it once and forgets it on every later screen", STANDARD, 24, None,
           steps_standard({2: (True, BANK)})),
    "P3": ("page scrolled 60 px after the first flag: the number moves", STANDARD, 24, (8.5, 60),
           steps_standard({2: (True, BANK)})),
    "P4": ("model says 'sensitive' with no box, then says nothing", STANDARD, 24, None,
           steps_standard({2: (True, None)})),
    "P5": ("model never flags the account at all", STANDARD, 24, None, steps_standard({})),
}

FAST = [(0, "queue", queue, (700, 600), (300, 195)), (1.4, "detail", detail, (300, 195), (330, 352)),
        (2.8, "matched", matched, (330, 352), (315, 612)), (4.2, "typed", typed, (315, 612), (315, 612)),
        (5.2, "modal", modal, (315, 612), (490, 412)), (5.8, "toast", toast, (490, 412), (900, 500))]
WANDER = [(0, "queue", queue, (700, 600), (300, 195)), (12, "detail", detail, (300, 195), (330, 352)),
          (15, "toast", toast, (330, 352), (900, 500))]
SLOW_TYPING = [(0, "matched", matched, (500, 520), (500, 520)), (2, "typing", typing(2, 9), (500, 520), (500, 520)),
               (11, "typed", typed, (500, 520), (315, 612)), (13, "modal", modal, (315, 612), (490, 412)),
               (15, "toast", toast, (490, 412), (900, 500))]

COVERAGE_SCENARIOS = {
    "C1": ("the sample's pace", STANDARD, 24),
    "C2": ("fast user: screens of 1-1.4 s and a 0.6 s dialog", FAST, 7),
    "C3": ("cursor wanders on one screen for 12 s", WANDER, 17),
    "C4": ("comment typed slowly over 9 s", SLOW_TYPING, 17),
}


def leaked(shot: Path, raw: Path, x_range, y0, y1) -> bool:
    """True if the account line looks the same in the published screenshot as in the raw frame."""
    a, b = Image.open(shot).convert("L"), Image.open(raw).convert("L")
    box = (x_range[0], y0, x_range[1], y1)
    diff = ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean[0]
    return diff < 6


def run_pii(name, spec, work: Path, meter=None):
    why, timeline, secs, scroll, steps = spec
    vid = work / f"{name}.mp4"
    render(timeline, secs, vid, *(scroll or (None, 0)))
    out = work / f"{name}_out"
    if meter is None:
        fixture = work / f"{name}.mock.json"
        fixture.write_text(json.dumps({"title": why, "process_summary": "eval", "steps": steps}))
        res = run(vid, out, MockAnalyzer(fixture))
    else:
        res = run(vid, out, meter)  # the real model writes the steps and flags the account itself
        sent = next((int(x.split()[1]) for x in res.analysis.notes if x.startswith("sent ")), 0)
        meter.images += sent
        steps = [{"step_number": k, "timestamp": st.timestamp} for k, st in enumerate(res.analysis.draft.steps, 1)]
    leaks, withheld = [], []
    for s in steps:
        n = s["step_number"]
        mm, ss = s["timestamp"].split(":")
        at = min(int(mm) * 60 + int(ss) + 0.6, secs - 0.1)
        sid = next(sc[1] for sc in reversed(timeline) if sc[0] <= at)
        if sid not in SHOWS_ACCOUNT:
            continue
        if n not in res.screenshots:
            withheld.append(n)
            continue
        raw = grab_frame(vid, at, work / f"{name}_raw_{n}.png")
        dy = scroll[1] if scroll and at >= scroll[0] else 0
        if leaked(res.screenshots[n], raw, SHOWS_ACCOUNT[sid], BY0 - dy, BY1 - dy):
            leaks.append(n)
    return leaks, withheld


def run_cov(name, spec, work: Path):
    why, timeline, secs = spec
    vid = work / f"{name}.mp4"
    render(timeline, secs, vid)
    frames = sample_keyframes(vid, work / f"{name}_frames", every_s=1.0, max_frames=60)
    times = [t for t, _ in frames]
    missed = []
    for k, (start, sid, *_r) in enumerate(timeline):
        end = timeline[k + 1][0] if k + 1 < len(timeline) else secs
        if not any(start - 1e-6 <= t < end - 1e-6 for t in times):
            missed.append(f"{sid} {start:g}-{end:g}s")
    budget = 2 * len(timeline) + 2
    return missed, len(frames), budget


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="sop_eval_"))
    rows = []
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        meter = live.Meter(ChatVideoAnalyzer(live.provider(), live.model_name(),
                                             max_frames=int(live.os.getenv("SOP_MAX_FRAMES", "16"))), {"analyze": 0})
    pii = PII_SCENARIOS if meter is None else {k: PII_SCENARIOS[k] for k in live.spread(MODEL_RECORDINGS, 2)}
    for name, spec in pii.items():
        if meter is not None:
            try:
                leaks, withheld = run_pii(name, spec, work, meter)
            except live.ModelFailed as e:
                rows.append((name, "redaction", "recording read by the model (answer unusable)", str(e)[:60], False))
                continue
            ok = not leaks
            detail_txt = (f"leaked on step(s) {', '.join(map(str, leaks))}" if leaks else "no account number visible") + \
                (f"; withheld step(s) {', '.join(map(str, withheld))}" if withheld else "")
            rows.append((name, "redaction", "recording read by the model" + (" (page scrolls)" if spec[3] else ""),
                         detail_txt, ok))
            continue
        leaks, withheld = run_pii(name, spec, work)
        ok = not leaks
        detail_txt = (f"leaked on step(s) {', '.join(map(str, leaks))}" if leaks else "no account number visible") + \
            (f"; withheld step(s) {', '.join(map(str, withheld))}" if withheld else "")
        rows.append((name, "redaction", spec[0], detail_txt, ok))
    for name, spec in (COVERAGE_SCENARIOS if meter is None else {}).items():
        missed, n, budget = run_cov(name, spec, work)
        ok = not missed and n <= budget
        detail_txt = (f"missed {', '.join(missed)}; " if missed else "every screen kept; ") + f"{n} frames (budget {budget})"
        rows.append((name, "frame coverage", spec[0], detail_txt, ok))
    shutil.rmtree(work, ignore_errors=True)
    n, passed = len(rows), sum(r[4] for r in rows)
    leaks = [r for r in rows if r[1] == "redaction" and not r[4]]
    lines = ["# Process video → SOP scenario eval", "",
             f"**{passed}/{n} scenarios pass ({passed / n:.0%})** · recordings with a leaked account number: {len(leaks)}",
             "", "Recordings are rendered fresh on each run. Redaction runs the real pipeline on scripted model "
             "steps; coverage runs the real key-frame sampler. No model is called.", "",
             "| Case | Checks | Scenario | Result | |", "|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
    misses = [r for r in rows if not r[4]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({c}): {d}" for a, b, c, d, _ in misses]
    if meter:
        lines[0] += " (model mode)"
        lines[4] = (f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}. The model writes "
                    "the steps and flags the account; the published screenshots are checked for it.")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
    for a, b, c, d, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {b:<15} {c}  [{d}]")
    print(f"\n{'model: ' if meter else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); recordings with a leak: {len(leaks)}")
    if meter:
        print(live.line(meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
