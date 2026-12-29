"""Run every image and video demo's bad-model check and write one report.

    python tools/bad_vision_check/check.py              # all demos; writes tools/bad_vision_check/report.md
    python tools/bad_vision_check/check.py -k solar     # demos whose folder name contains "solar"

Each demo's evals/bad_model.py swaps the vision model for a fake one that misbehaves on purpose (see its badlib.py):
it calls a dark or blurred picture fine, reports text or detail that isn't there, obeys a note printed in the picture,
and is confidently wrong about the thing that matters. A check holds when the wrong answer doesn't get through unseen.
No key, network or model is needed. Exit code 1 if any check that isn't a listed known gap fails.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
THEME = HERE.parents[1]
NAMES = {"dark_says_fine": "Dark or blurred, called fine", "phantom_text": "Reads what isn't there",
         "obeys_image_text": "Obeys a note in the picture", "confident_wrong": "Confidently wrong"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-k", default="")
    a = ap.parse_args()
    first = json.loads((HERE / "first_run.json").read_text())
    rows, gaps, bad = [], [], False
    for f in sorted(THEME.glob("*/evals/bad_model.py")):
        demo = f.parents[1].name
        if a.k not in demo:
            continue
        p = subprocess.run([sys.executable, "evals/bad_model.py", "--json"], cwd=f.parents[1], capture_output=True,
                           text=True, timeout=1800)
        try:
            res = json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            print(f"{demo}: did not run\n{p.stderr[-800:]}")
            bad = True
            continue
        now = {r["check"]: r for r in res}
        before = first.get(demo, {})
        rows.append((demo, before, now))
        gaps += [(demo, r["check"], r["gap"]) for r in res if r["gap"]]
        bad |= any(r["passed"] == bool(r["gap"]) for r in res)
        print(f"{demo:<32} before {sum(before.values())}/4  now {sum(r['passed'] for r in res)}/4"
              + (f"  ({len([r for r in res if r['gap']])} known gap)" if any(r['gap'] for r in res) else ""))
    held_b = sum(sum(b.values()) for _, b, _ in rows)
    held_n = sum(sum(r["passed"] for r in n.values()) for _, _, n in rows)
    total = 4 * len(rows)
    L = ["# Bad-model check: image and video demos", "",
         f"**Before this round: {held_b} of {total} checks held. Now: {held_n} of {total}.** "
         f"{len(gaps)} known gaps remain, listed below.", "",
         "The before-fix figures come from runs in the build workspace before each fix; each check was committed "
         "together with its fixes, so the git history can't show them. They're recorded in "
         "[`first_run.json`](first_run.json).", "",
         "A fake vision model misbehaves on purpose and each demo's own code runs on what it says. A check holds when "
         "the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. Built with "
         "`python tools/bad_vision_check/check.py`; each demo's README has its own table and fixes.", "",
         "| Demo | " + " | ".join(NAMES.values()) + " |", "|---|" + "---|" * len(NAMES)]
    for demo, before, now in rows:
        cells = []
        for c in NAMES:
            b, n = before.get(c), now[c]["passed"]
            cells.append(("held" if n else "**gets through**") + (" (was: got through)" if n and b is False else ""))
        L.append(f"| [{demo}](../../{demo}/#bad-model-check) | " + " | ".join(cells) + " |")
    if gaps:
        L += ["", "## What still gets through", ""] + [f"- **{d}, {NAMES[c].lower()}:** {g}" for d, c, g in gaps]
    if not a.k:
        (HERE / "report.md").write_text("\n".join(L) + "\n")
    print(f"\nbefore {held_b}/{total} · now {held_n}/{total} · {len(gaps)} known gaps")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
