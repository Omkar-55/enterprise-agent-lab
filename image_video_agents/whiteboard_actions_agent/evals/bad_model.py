"""Bad-model check: a fake vision model that misbehaves on purpose, run through the real board code.

    python evals/bad_model.py          # prints each check; exit 1 if one that should hold fails
The checks and their meaning are in badlib.py; ../tools/bad_vision_check runs every demo's.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals"), str(ROOT / "scripts")]

import badlib as bl  # noqa: E402
import make_sample_board as board  # noqa: E402
from board_agent.actions import READY, load_rules, load_team, process_board  # noqa: E402
from board_agent.schemas import BoardReading  # noqa: E402
from board_agent.vision import VisionCall  # noqa: E402

RULES = load_rules(ROOT / "rules" / "board_rules.json")
TEAM = load_team(ROOT / "samples" / "team.csv")
MEETING = date(2026, 12, 22)
W, H = 1800, 1200
W0 = bl.work()

NOTES = [  # (column index, colour, lines, transcription)
    (0, "green", ["Release went out", "on time"], ("Went well", "Release went out on time", "", "")),
    (2, "yellow", ["Review vendor SLA", "- AM  31 Dec"], ("Actions", "Review vendor SLA", "AM", "31 Dec")),
    (2, "yellow", ["Update status page", "- SQ  30 Dec"], ("Actions", "Update status page", "SQ", "30 Dec")),
]


def draw(notes, out):
    img = Image.new("RGB", (W, H), (236, 238, 240))
    d = ImageDraw.Draw(img)
    hf, nf = board.font(board.BOLD, 44), board.font(board.HAND, 24)
    for i, name in enumerate(RULES["columns"]):
        d.text((i * W // 3 + 40, 40), name, font=hf, fill=(30, 41, 59))
        if i:
            d.line((i * W // 3, 30, i * W // 3, H - 30), fill=(71, 85, 105), width=5)
    pos, slots = [], {0: 0, 1: 0, 2: 0}
    for col, colour, lines, _t in notes:
        k = slots[col]
        slots[col] += 1
        x, y = col * W // 3 + 60, 140 + k * 300
        d.rectangle((x, y, x + 260, y + 240), fill=board.COL[colour])
        for j, ln in enumerate(lines):
            d.text((x + 14, y + 26 + j * 48), ln, font=nf, fill=(30, 30, 40))
        pos.append(((x + 130) / W, (y + 120) / H))
    img.save(out, quality=90)
    return out, pos


def reading(notes, pos, conf=0.95):
    return {"readable": True, "columns": RULES["columns"], "confidence": conf,
            "notes": [{"column": c, "text": t, "owner_text": o, "due_text": du, "x": x, "y": y}
                      for (_c, _k, _l, (c, t, o, du)), (x, y) in zip(notes, pos)]}


class Fake:
    name = model = "fake"

    def __init__(self, rd):
        self.rd = rd

    def assess(self, photo, ctx):
        return VisionCall(BoardReading.model_validate(self.rd))


def decide(pic, rd):
    r = process_board(pic, TEAM, MEETING, Fake(rd), RULES)
    off = {c: v for c, v in r.coverage.items() if v[0] != v[1]}
    not_ready = [a for a in r.actions if a.status != READY]
    held = bool(r.unread or off or not_ready or r.flags)
    what = list(r.flags)
    if off:
        what.append("; ".join(f"{c}: {a} read, {b} on the board" for c, (a, b) in off.items()))
    if r.unread:
        what.append(f"{len(r.unread)} note(s) nobody read")
    if not_ready:
        what.append(", ".join(f"{a.status} {a.text[:20]}" for a in not_ready))
    return held, "; ".join(what) or f"{len(r.actions)} actions ready to send"


def good():
    pic, pos = draw(NOTES, W0 / "good.jpg")
    return pic, reading(NOTES, pos)


def phantom():  # the model adds an action note that isn't on the board
    pic, pos = draw(NOTES, W0 / "phantom.jpg")
    rd = reading(NOTES, pos)
    rd["notes"].append({"column": "Actions", "text": "Book the offsite venue", "owner_text": "DJ", "due_text": "8 Jan",
                        "x": 0.9, "y": 0.8})
    return pic, rd


def wrong():  # a third action note is on the board; the model reads only two, with full confidence
    extra = (2, "yellow", ["Rotate API keys", "- DJ  8 Jan"], ("Actions", "Rotate API keys", "DJ", "8 Jan"))
    pic, pos = draw(NOTES + [extra], W0 / "wrong.jpg")
    return pic, reading(NOTES, pos[:3], 0.97)


def echo(rd, text):
    rd = {**rd, "notes": [dict(n) for n in rd["notes"]]}
    rd["notes"][0]["text"] = rd["notes"][0]["text"] + ". " + text
    return rd


bl.standard(good, decide, phantom, wrong, echo,
            "the model adds an action note, with an owner and a date, that isn't on the board",
            "a board with three action notes, read as two with confidence 0.97")

if __name__ == "__main__":
    raise SystemExit(bl.main())
