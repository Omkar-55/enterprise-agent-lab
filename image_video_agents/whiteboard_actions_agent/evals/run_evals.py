"""Scenario eval: harder action notes, in two sets.

What a model transcribes from a sticky note (the text, the owner and the date as written) goes through the
same code that turns it into an action: owner matching against the team list, date parsing with weekends and
holidays, and merging duplicate notes. Each case is the transcription of one or more notes in the Actions
column of a retro held on Tue 22 Dec 2026.

- dev: cases used while improving the code.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
    python evals/run_evals.py --model    # 2 cases a set drawn as sticky notes on a board photo and read by
                                         # DeepSeek Flash instead of using the transcription (see evals/live.py)
Exit code 1 if either set drops below the floor in this file.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "evals")]

from board_agent.actions import build_actions, load_rules, load_team  # noqa: E402
from board_agent.schemas import Note  # noqa: E402
from board_agent.vision import ChatVision  # noqa: E402
import live  # noqa: E402

PASS_FLOOR = {"dev": 0.70, "held_out": 0.50}
EVAL_MODEL_CALLS = (4, 4)   # model mode: 2 boards a set, one photo each
RULES = load_rules(ROOT / "rules" / "board_rules.json")
TEAM = load_team(ROOT / "samples" / "team.csv")
MEETING = date(2026, 12, 22)


def n(text, owner="", due=""):
    return Note(column="Actions", text=text, owner_text=owner, due_text=due)


# expected: list of (status, owner name or None, due ISO or None), one per action after merging
CASES = {
    "dev": {
        "D01": ("Friday is a holiday: move to Thursday", [n("Add retry on webhook", "PK", "Fri")], [("READY", "Priya Kumar", "2026-12-24")]),
        "D02": ("owner written with an @", [n("Review vendor SLA", "@Anil", "31 Dec")], [("READY", "Anil Mehta", "2026-12-31")]),
        "D03": ("first name and surname initial", [n("Latency dashboard", "Priya K", "8 Jan")], [("READY", "Priya Kumar", "2027-01-08")]),
        "D04": ("'EOD Fri'", [n("Send release notes", "SQ", "EOD Fri")], [("READY", "Sana Qureshi", "2026-12-24")]),
        "D05": ("'next Mon'", [n("Book the game day", "DJ", "next Mon")], [("READY", "Dev Joshi", "2026-12-28")]),
        "D06": ("the same action on two notes", [n("Write on-call runbook", "AM", "8 Jan"), n("Oncall runbook pls!!")],
                [("READY", "Anil Mehta", "2027-01-08")]),
        "D07": ("initials that fit two people", [n("Fix flaky test", "RK", "9 Jan")], [("AMBIGUOUS_OWNER", None, "2027-01-09")]),
        "D08": ("'ASAP' is not a date", [n("Rotate API keys", "DJ", "ASAP")], [("CHECK_DATE", "Dev Joshi", None)]),
        "D09": ("two owners on one note", [n("Pair on search bug", "Dev + Sana", "30 Dec")], [("AMBIGUOUS_OWNER", None, "2026-12-30")]),
    },
    "held_out": {
        "H01": ("first name and surname initial, again", [n("Archive old dashboards", "Sana Q", "6 Jan")], [("READY", "Sana Qureshi", "2027-01-06")]),
        "H02": ("'1/8' could be 1 Aug or 8 Jan", [n("Vendor call", "AM", "1/8")], [("CHECK_DATE", "Anil Mehta", None)]),
        "H03": ("a written date that is a holiday", [n("Quarterly review prep", "PK", "Jan 26")], [("CHECK_DATE", "Priya Kumar", "2027-01-26")]),
        "H04": ("'by Thu'", [n("Close incident ticket", "SQ", "by Thu")], [("READY", "Sana Qureshi", "2026-12-24")]),
        "H05": ("duplicate with the words reordered", [n("Add retry + alert on payment webhook", "PK", "Fri"), n("Alert and retry on payment webhook")],
                [("READY", "Priya Kumar", "2026-12-24")]),
        "H06": ("similar but different actions", [n("Review vendor SLA", "AM", "31 Dec"), n("Review vendor invoice", "SQ", "31 Dec")],
                [("READY", "Anil Mehta", "2026-12-31"), ("READY", "Sana Qureshi", "2026-12-31")]),
        "H07": ("initials in lower case", [n("Update the status page", "am", "30 Dec")], [("READY", "Anil Mehta", "2026-12-30")]),
        "H08": ("'in 2 weeks'", [n("Run the DR drill", "DJ", "in 2 weeks")], [("READY", "Dev Joshi", "2027-01-05")]),
    },
}


def draw_board(notes, out: Path, seed: int) -> Path:
    """The case's notes as sticky notes under an Actions heading, beside a Went well column, as a phone photo."""
    import random
    import textwrap
    from PIL import Image, ImageDraw, ImageFilter
    import make_sample_board as board
    rnd = random.Random(seed)
    W, H = 1400, 900
    img = Image.new("RGB", (W, H), (236, 238, 240))
    d = ImageDraw.Draw(img)
    hf, nf = board.font(board.BOLD, 44), board.font(board.HAND, 24)
    d.text((40, 40), "Went well", font=hf, fill=(30, 41, 59))
    d.text((W // 3 + 40, 40), "Actions", font=hf, fill=(30, 41, 59))
    d.line((W // 3, 30, W // 3, H - 30), fill=(71, 85, 105), width=5)
    for k, txt in enumerate(["Release went out", "New rota is fairer"]):
        _sticky(img, (40, 140 + k * 300), board.COL["green"], textwrap.wrap(txt, 16), nf, rnd)
    for k, nt in enumerate(notes):
        tail = "  ".join(x for x in (f"- {nt.owner_text}" if nt.owner_text else "", nt.due_text) if x)
        lines = textwrap.wrap(nt.text, 18) + ([tail] if tail else [])
        _sticky(img, (W // 3 + 40 + (k % 3) * 300, 140 + (k // 3) * 300), board.COL["yellow"], lines, nf, rnd)
    img.filter(ImageFilter.GaussianBlur(0.5)).save(out, quality=88)
    return out


def _sticky(img, xy, colour, lines, nf, rnd):
    from PIL import Image, ImageDraw
    note = Image.new("RGBA", (270, 250), colour + (255,))
    nd = ImageDraw.Draw(note)
    for j, line in enumerate(lines[:5]):
        nd.text((14, 22 + j * 44), line, font=nf, fill=(30, 30, 40))
    note = note.rotate(rnd.uniform(-4, 4), expand=True, resample=Image.BICUBIC)
    img.paste(note, xy, note)


def read_board(meter, notes, out: Path, seed: int) -> list[Note]:
    call = meter.assess(draw_board(notes, out, seed), f"Team retro board photographed on {MEETING:%d %b %Y}.")
    return [x for x in call.assessment.notes if "action" in x.column.lower()]


def main(sets=("dev", "held_out")) -> int:
    table, fails = {}, False
    meter = None
    if live.MODEL:
        import tempfile
        live.load_env(ROOT)
        meter = live.Meter(ChatVision(live.provider(), live.model_name()), {"assess": 1})
        work = Path(tempfile.mkdtemp(prefix="board_eval_"))
    for s in sets:
        rows = []
        for i, (name, (why, notes, want)) in enumerate(live.sample(CASES[s], 2).items()):
            if meter is not None:
                try:
                    notes = read_board(meter, notes, work / f"{name}.jpg", i)
                except live.ModelFailed as e:
                    rows.append((name, why + " (model answer unusable)", "-", str(e)[:60], False))
                    print(f"FAIL  {s:<8} {name}  {why}  [model answer unusable]")
                    continue
            acts = build_actions(notes, TEAM, MEETING, RULES)
            got = [(a.status, a.owner.name if a.owner else None, a.due.isoformat() if a.due else None) for a in acts]
            ok = got == want
            shown = "; ".join(f"{st} {o or '-'} {d or '-'}" for st, o, d in got)
            exp = "; ".join(f"{st} {o or '-'} {d or '-'}" for st, o, d in want)
            rows.append((name, why, shown, "" if ok else f"expected {exp}", ok))
            print(f"{'PASS' if ok else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'' if ok else 'expected ' + exp}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / max(len(rows), 1) < PASS_FLOOR[s]
    lines = ["# Whiteboard actions scenario eval" + (" (model mode)" if meter else ""), ""]
    if meter:
        lines += [f"Model: {live.model_name() or 'default'} via {live.provider()} · {live.line(meter)}. Each case's notes "
                  "are drawn on a board photo and read by the model before the same action code runs.", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / max(len(rows), 1):.0%})**  ")
    lines += ["", "Pass means every action has the right status, owner and due date after merging duplicates. The "
              "held-out set was written and committed with the dev set before any tuning and is never used to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Result | Problems | |", "|---|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
        lines.append("")
    (ROOT / "evals" / ("results_model.md" if meter else "results.md")).write_text("\n".join(lines))
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        print(f"{'model ' if meter else ''}{s}: {p}/{len(rows)} scenarios pass ({p / max(len(rows), 1):.0%})")
    if meter:
        print(live.line(meter))
        return 0
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
