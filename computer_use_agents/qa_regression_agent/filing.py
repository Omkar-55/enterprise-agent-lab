"""Turn failed checks into bug reports, and file them in the tracker through the browser.

Filing is a fixed procedure, not a judgement call, so it runs as scripted steps (no model):
search the tracker for the check ID first, skip anything already open, and only then fill the
New issue form. The "Create issue" click goes through the approval gate like any other outward action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from cua_kit.scripted import ScriptedPlanner, StepFailed, result_text

from .agent import CheckResult

COMPONENTS = {"Orders": "Orders", "Returns": "Returns", "Account": "Account"}


@dataclass
class Filed:
    check_id: str
    status: str  # filed | duplicate | declined | failed
    issue_id: str | None = None
    note: str = ""


def bug_title(r: CheckResult, release: str) -> str:
    return f"[{r.id}] {r.title}: fails on {release}"


def bug_body(r: CheckResult, release: str, run_id: str) -> str:
    steps = "\n".join(f"{n}. {s}" for n, s in enumerate(r.steps, 1)) or "(see checklist)"
    return (
        f"Found by the QA regression agent, run {run_id}, build {release}.\n\n"
        f"Steps to reproduce\n{steps}\n\n"
        f"Expected\n{r.expected}\n\n"
        f"Actual\n{r.observed}\n\n"
        f"Page at failure: {r.page_url}\n"
        f"Evidence: screenshot {r.screenshot.rsplit('/', 1)[-1]} in the run folder; full action log in audit.jsonl\n"
        + (f"\nNotes\n{r.notes}\n" if r.notes else "")
    )


def file_bugs(browser: Any, tracker: str, failures: list[CheckResult], release: str, run_id: str) -> list[Filed]:
    out: list[Filed] = []
    bot = ScriptedPlanner(browser)
    for r in failures:
        try:
            bot.must("navigate", url=f"{tracker}/issues?q={r.id}")
            listing = bot.must("get_page_text")
            existing = re.search(rf"(BUG-\d+)\s+\[{re.escape(r.id)}\][^\n]*\s+P\d\s+Open", listing)
            if existing:
                out.append(Filed(r.id, "duplicate", existing.group(1), "already open; not filed again"))
                continue
            bot.must("navigate", url=f"{tracker}/issues/new")
            page = bot.must("read_page", filter="interactive")
            bot.must("form_input", target=bot.target(bot.ref("textbox", "^Title$", page)), value=bug_title(r, release))
            bot.must("form_input", target=bot.target(bot.ref("combobox", "^Priority$", page)), value=r.priority)
            bot.must("form_input", target=bot.target(bot.ref("combobox", "^Component$", page)), value=COMPONENTS.get(r.area, "Orders"))
            bot.must("form_input", target=bot.target(bot.ref("textbox", "^Description$", page)), value=bug_body(r, release, run_id))
            click = bot.call("left_click", target=bot.target(bot.ref("button", "^Create issue$", page)))
            if click.get("is_error"):
                out.append(Filed(r.id, "declined", note=result_text(click)[:200]))
                continue
            m = re.search(r"BUG-\d+", bot.must("get_page_text"))
            out.append(Filed(r.id, "filed", m.group(0) if m else None))
        except StepFailed as exc:
            out.append(Filed(r.id, "failed", note=str(exc)))
    return out


def review_packet(failures_by_title: dict[str, CheckResult]):
    """What the approver reads before a bug is filed: the draft as it sits in the form."""

    def render(browser: Any, description: str) -> str:
        values = browser.form_values()
        return (
            f"Title:     {values.get('title', '')}\n"
            f"Priority:  {values.get('priority', '')}    Component: {values.get('component', '')}\n"
            f"{'-' * 72}\n{values.get('body', '')}"
        )

    return render
