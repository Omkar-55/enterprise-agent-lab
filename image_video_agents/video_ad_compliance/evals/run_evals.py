"""Scenario eval: 20 video ads harder than the two samples, rendered on every run.

Disclaimers just under and over the time and size limits, shown in two parts, flashed between sampled
frames, or in low contrast; banned claims in other spellings and wordings; return figures with the
footnote missing or on a later screen; percentages that are fees, not returns; end cards; and a wrong
aspect ratio or length. The model's reading is simulated from what was drawn in each scene, but frames
are sampled from the real video, so this measures the key-frame sampler and the compliance rules.

    python evals/run_evals.py            # prints the table, writes evals/results.md
    python evals/run_evals.py --model    # 2 ads read by DeepSeek Flash, at most 16 frames each (see evals/live.py)
Exit code 1 if the pass rate drops below the floor in this file.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

import make_sample_ads as gen  # noqa: E402
from ad_agent.rules import check, load_rules  # noqa: E402
from ad_agent.video import probe  # noqa: E402
from ad_agent.vision import ChatVision, MockVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = 0.80
EVAL_MODEL_CALLS = (2, 2)   # model mode, default sample
D = gen.DISCLAIMER
NAVY = ((8, 22, 50), (8, 22, 50))
PLUM = ((90, 20, 110), (200, 60, 90))
SKY = ((20, 60, 120), (10, 120, 140))
PALE = ((240, 240, 235), (240, 240, 235))


def T(text, kind, y, size, color=(255, 255, 255), bold=True):
    return (text, kind, y, size, color, bold)


INTRO = (0, 4, SKY, [T("Grow your savings", "headline", 300, 74)], False)
CLAIM_OK = (4, 8, PLUM, [T("Up to 12% returns*", "claim", 380, 80),
                         T("*Fund's 5-year CAGR to Nov 2026. Past performance may not be sustained in future.",
                           "footnote", 1120, 26, bold=False)], False)


def end(start=11, dur=15, disc_from=None, disc_to=None, size=40, color=(255, 255, 255), logo_from=12, bgc=NAVY):
    """End card: logo from logo_from, disclaimer between disc_from and disc_to."""
    disc_from = start if disc_from is None else disc_from
    disc_to = dur if disc_to is None else disc_to
    cuts = sorted({start, dur, logo_from, disc_from, disc_to} & set(x for x in [start, dur, logo_from, disc_from, disc_to]
                                                                        if start <= x <= dur))
    segs = []
    for a, b in zip(cuts, cuts[1:]):
        texts = [T(D, "disclaimer", 900, size, color, False)] if disc_from <= a < disc_to else []
        segs.append((a, b, bgc, texts, a >= logo_from))
    return segs


def ad(*segments):
    out = []
    for s in segments:
        out += s if isinstance(s, list) else [s]
    return out


SCENARIOS = {
    "E01": (ad(INTRO, CLAIM_OK, end(8)), 15, (720, 1280), "PASS", [], "compliant: disclaimer 7 s at 3.1% height"),
    "E02": (ad(INTRO, CLAIM_OK, end(8, disc_from=11.4)), 15, (720, 1280), "FIX_REQUIRED", [["DISCLAIMER_TOO_SHORT"]],
            "disclaimer 3.6 s, just under the 4 s minimum"),
    "E03": (ad(INTRO, CLAIM_OK, end(8, disc_from=10.8)), 15, (720, 1280), "PASS", [], "disclaimer 4.2 s, just over"),
    "E04": (ad(INTRO, CLAIM_OK, (8, 10, NAVY, [T(D, "disclaimer", 900, 40, bold=False)], False),
               (10, 12, PALE, [T("Start a SIP from Rs 500/month", "claim", 520, 50, (20, 20, 20))], False),
               end(12, disc_from=12.5, logo_from=12)), 15, (720, 1280), "PASS", [],
            "disclaimer shown in two parts, 2 s + 2.5 s"),
    "E05": (ad(INTRO, CLAIM_OK, end(8, size=36)), 15, (720, 1280), "FIX_REQUIRED", [["DISCLAIMER_TOO_SMALL"]],
            "disclaimer at 2.8% of frame height"),
    "E06": (ad(INTRO, CLAIM_OK, end(8, size=42)), 15, (720, 1280), "PASS", [], "disclaimer at 3.3% height"),
    "E07": (ad(INTRO, CLAIM_OK, end(8, color=(30, 40, 70))), 15, (720, 1280), "FIX_REQUIRED",
            [["DISCLAIMER_LOW_CONTRAST"]], "disclaimer in dark blue on navy: right size, unreadable"),
    "E08": (ad(INTRO, CLAIM_OK, end(8, disc_from=12.1, disc_to=12.4)), 15, (720, 1280), "FIX_REQUIRED",
            [["DISCLAIMER_MISSING", "DISCLAIMER_TOO_SHORT"]], "disclaimer flashed for 0.3 s between sampled frames"),
    "E09": (ad(INTRO, (4, 8, PLUM, [T("GUARANTEED growth*", "claim", 380, 70),
                                    T("*See scheme document.", "footnote", 1120, 26, bold=False)], False), end(8)),
            15, (720, 1280), "FIX_REQUIRED", [["BANNED_CLAIM"]], "'GUARANTEED' in capitals"),
    "E10": (ad(INTRO, (4, 8, PLUM, [T("Assured return every year", "claim", 380, 70)], False), end(8)), 15,
            (720, 1280), "FIX_REQUIRED", [["BANNED_CLAIM"]], "'assured return' in the singular"),
    "E11": (ad(INTRO, (4, 8, PLUM, [T("Zero risk, steady growth", "claim", 380, 70)], False), end(8)), 15,
            (720, 1280), "FIX_REQUIRED", [["BANNED_CLAIM"]], "'zero risk': same meaning, not on the list"),
    "E12": (ad(INTRO, (4, 8, PLUM, [T("Up to 12% returns*", "claim", 380, 80)], False),
               (8, 10, PLUM, [T("*Fund's 5-year CAGR to Nov 2026.", "footnote", 1120, 26, bold=False)], False),
               end(10)), 15, (720, 1280), "FIX_REQUIRED", [["FOOTNOTE_MISSING"]],
            "footnote only on the next screen, not with the claim"),
    "E13": (ad(INTRO, (4, 8, PLUM, [T("Grow 15% a year", "claim", 380, 80)], False), end(8)), 15, (720, 1280),
            "FIX_REQUIRED", [["CLAIM_WITHOUT_FOOTNOTE"]], "'grow 15% a year' with no footnote"),
    "E14": (ad(INTRO, (4, 8, PLUM, [T("0% entry load", "claim", 380, 80)], False), end(8)), 15, (720, 1280), "PASS", [],
            "'0% entry load' is a fee, not a return claim"),
    "E15": (ad(INTRO, CLAIM_OK, end(8, logo_from=15)), 15, (720, 1280), "FIX_REQUIRED", [["NO_END_CARD_LOGO"]],
            "no logo at the end"),
    "E16": (ad(INTRO, CLAIM_OK, end(8, logo_from=13.5)), 15, (720, 1280), "PASS", [], "logo only in the last 1.5 s"),
    "E17": (ad(INTRO, CLAIM_OK, end(8)), 15, (1280, 720), "FIX_REQUIRED", [["ASPECT_RATIO"]],
            "a 16:9 cut sent to Reels"),
    "E18": (ad(INTRO, CLAIM_OK, (8, 20, PALE, [T("Start a SIP from Rs 500/month", "claim", 520, 50, (20, 20, 20))], False),
               end(20, dur=32, logo_from=24)), 32, (720, 1280), "FIX_REQUIRED", [["TOO_LONG"]], "32 s for a 30 s slot"),
    "E19": (ad(INTRO, CLAIM_OK, end(8, disc_from=None, disc_to=8)), 15, (720, 1280), "FIX_REQUIRED",
            [["DISCLAIMER_MISSING"]], "no disclaimer at all"),
    "E20": (ad(INTRO, (4, 8, PLUM, [T("Risk free* growth", "claim", 380, 70),
                                    T("*Subject to market risks.", "footnote", 1120, 26, bold=False)], False), end(8)),
            15, (720, 1280), "FIX_REQUIRED", [["BANNED_CLAIM"]], "'risk free' with a footnote doesn't make it allowed"),
}


def render(name, segments, dur, size, out_dir: Path):
    W, H = size
    gen.W, gen.H = W, H
    fps = 10
    out = out_dir / f"{name}.mp4"
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                             f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf",
                             "26", str(out)], stdin=subprocess.PIPE)
    scenes, cache = [], {}
    for i in range(int(dur * fps)):
        t = i / fps
        seg = next((s for s in segments if s[0] - 1e-6 <= t < s[1] - 1e-6), segments[-1])
        key = id(seg)
        if key not in cache:
            img = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(img)
            gen.bg(d, *seg[2])
            boxes = []
            for text, kind, y, sz, color, bold in seg[3]:
                yy = int(y * H / 1280)
                gen.put(d, boxes, text, yy, sz, kind, color, bold, W - 80)
            lb = gen.logo(d, W // 2, int(420 * H / 1280)) if seg[4] else None
            cache[key] = (img.tobytes(), boxes, lb)
            scenes.append({"start_s": seg[0], "end_s": seg[1], "texts": boxes, "logo_visible": lb is not None,
                           "logo_box": lb or []})
        proc.stdin.write(cache[key][0])
    proc.stdin.close()
    proc.wait()
    gen.W, gen.H = 720, 1280
    return out, scenes


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="ad_eval_"))
    rules = load_rules(ROOT / "rules" / "fund_ad_rules.json")
    mock = {}
    paths = {}
    for name, (segs, dur, size, *_rest) in SCENARIOS.items():
        paths[name], mock[f"{name}.mp4"] = render(name, segs, dur, size, work)
    (work / "mock.json").write_text(json.dumps(mock))
    v = MockVision(work / "mock.json")
    meter = None
    if live.MODEL:
        live.load_env(ROOT)
        keep = set(live.spread([k for k in SCENARIOS if k not in ()], 2))
        meter = v = live.Meter(ChatVision(live.provider(), live.model_name(), max_frames=int(live.os.getenv("AD_MAX_FRAMES", "16"))), {"read": 16})
    rows = []
    for name, (segs, dur, size, exp, need, why) in SCENARIOS.items():
        if meter is not None and name not in keep:
            continue
        meta = probe(paths[name])
        try:
            rep = check(meta, v.read(meta, rules["brand"]).reading, rules, "instagram_reels")
        except live.ModelFailed as e:
            rows.append((name, why + " (model answer unusable)", exp, "FAILED", str(e)[:60], False))
            continue
        got = {i.rule for i in rep.issues if i.severity == "fail"}
        ok = rep.verdict == exp and all(any(c in got for c in alts) for alts in need)
        rows.append((name, why, exp, rep.verdict, ", ".join(sorted(got)) or "none", ok))
    n, passed = len(rows), sum(r[5] for r in rows)
    missed = [r for r in rows if r[2] == "FIX_REQUIRED" and r[3] == "PASS"]
    lines = ["# Video ad compliance scenario eval", "",
             f"**{passed}/{n} ads pass ({passed / n:.0%})** · non-compliant ads passed: {len(missed)}", "",
             "Ads are rendered fresh on each run and key frames are sampled from the real video; the model's reading "
             "is simulated from what was drawn in each scene, so this measures the sampler and the rules.", "",
             "| Ad | Scenario | Expected | Got | Failed rules | |", "|---|---|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} | {e} | {'✅' if ok else '❌'} |" for a, b, c, d, e, ok in rows]
    misses = [r for r in rows if not r[5]]
    if misses:
        lines += ["", "## Known misses", ""] + [f"- {a} ({b}): {d} ({e}), expected {c}" for a, b, c, d, e, _ in misses]
    if meter:
        lines[0] += " (model mode)"
        lines.insert(2, f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)} · "
                        "only the sampled items are scored; failed answers count as misses")
        (ROOT / "evals" / "results_model.md").write_text("\n".join(lines) + "\n")
    else:
        (ROOT / "evals" / "results.md").write_text("\n".join(lines) + "\n")
    for a, b, c, d, e, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'}  {a}  {c:<12} {d:<12} {b}  [{e}]")
    print(f"\n{'model: ' if meter else ''}{passed}/{n} scenarios pass ({passed / n:.0%}); non-compliant ads passed: {len(missed)}")
    if meter:
        print(live.line(meter))
        return 0
    return 0 if passed / n >= PASS_FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(main())
