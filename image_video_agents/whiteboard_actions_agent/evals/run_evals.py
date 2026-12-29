"""Scenario eval: harder action notes, in two sets.

What a model transcribes from a sticky note (the text, the owner and the date as written) goes through the
same code that turns it into an action: owner matching against the team list, date parsing with weekends and
holidays, and merging duplicate notes. Each case is the transcription of one or more notes in the Actions
column of a retro held on Tue 22 Dec 2026.

- dev: cases used while improving the code.
- held_out: written and committed together with the dev set, before any tuning, and never used to tune.

    python evals/run_evals.py            # both sets; writes evals/results.md
Exit code 1 if either set drops below the floor in this file.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from board_agent.actions import build_actions, load_rules, load_team  # noqa: E402
from board_agent.schemas import Note  # noqa: E402

PASS_FLOOR = {"dev": 0.0, "held_out": 0.0}  # first run, before tuning: raised once the dev fixes land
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


def main(sets=("dev", "held_out")) -> int:
    table, fails = {}, False
    for s in sets:
        rows = []
        for name, (why, notes, want) in CASES[s].items():
            acts = build_actions(notes, TEAM, MEETING, RULES)
            got = [(a.status, a.owner.name if a.owner else None, a.due.isoformat() if a.due else None) for a in acts]
            ok = got == want
            shown = "; ".join(f"{st} {o or '-'} {d or '-'}" for st, o, d in got)
            exp = "; ".join(f"{st} {o or '-'} {d or '-'}" for st, o, d in want)
            rows.append((name, why, shown, "" if ok else f"expected {exp}", ok))
            print(f"{'PASS' if ok else 'FAIL'}  {s:<8} {name}  {why}  [{shown}]  {'' if ok else 'expected ' + exp}")
        table[s] = rows
        fails |= sum(r[4] for r in rows) / len(rows) < PASS_FLOOR[s]
    lines = ["# Whiteboard actions scenario eval", ""]
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        lines.append(f"**{s.replace('_', '-')}: {p}/{len(rows)} ({p / len(rows):.0%})**  ")
    lines += ["", "Pass means every action has the right status, owner and due date after merging duplicates. The "
              "held-out set was written and committed with the dev set before any tuning and is never used to tune.", ""]
    for s, rows in table.items():
        lines += [f"## {s.replace('_', '-')}", "", "| Case | Scenario | Result | Problems | |", "|---|---|---|---|---|"]
        lines += [f"| {a} | {b} | {c} | {d or '-'} | {'✅' if ok else '❌'} |" for a, b, c, d, ok in rows]
        lines.append("")
    (ROOT / "evals" / "results.md").write_text("\n".join(lines))
    for s, rows in table.items():
        p = sum(r[4] for r in rows)
        print(f"{s}: {p}/{len(rows)} ({p / len(rows):.0%})")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
