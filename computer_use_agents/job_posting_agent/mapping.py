"""Map one approved job spec onto each board's fields and limits, and check what a board will publish.

Each board has its own rules (HireLoop: 5 skills, 1000 characters, banded experience and pay). The mapping
is code, so its choices are visible: which skills are dropped, which description is used, which band is
picked. `expected` is what the board's preview must show; `diff` compares it with the preview the agent
produced, and a publish is only offered to a person when the diff is empty.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .apps.portals import EXP_BANDS, PAY_BANDS


@dataclass
class BoardPlan:
    board: str
    form: dict[str, str]                 # what to enter, by the board's own field names
    expected: dict[str, str]             # what the preview and the live posting must show
    notes: list[str] = field(default_factory=list)
    blocked: str = ""                    # a reason the spec can't go on this board as written


def load_spec(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def _band(lo: int, hi: int, bands: list[str], unit: str) -> str | None:
    want = f"{lo}-{hi} years" if unit == "years" else f"₹{lo}-{hi} LPA"
    return want if want in bands else None


def plan(spec: dict) -> dict[str, BoardPlan]:
    exp, pay = spec["experience_years"], spec["salary_lpa"]
    exp_text, pay_text = f"{exp['min']}-{exp['max']} years", f"₹{pay['min']}-{pay['max']} LPA"
    desc = spec["description"].strip()
    skills = spec["skills"]
    wn = BoardPlan("worknest", form={
        "title": spec["title"], "city": spec["city"], "work_mode": spec["work_mode"], "employment_type": spec["employment_type"],
        "exp_min": str(exp["min"]), "exp_max": str(exp["max"]), "salary_min": str(pay["min"]), "salary_max": str(pay["max"]),
        "skills": ", ".join(skills), "description": desc, "apply_email": spec["apply_email"]},
        expected={"title": spec["title"], "city": spec["city"], "work_mode": spec["work_mode"], "employment_type": spec["employment_type"],
                  "experience": exp_text, "salary": pay_text, "skills": ", ".join(skills), "description": desc,
                  "apply_email": spec["apply_email"]})
    if len(desc) > 2000:
        wn.blocked = f"description is {len(desc)} characters; WorkNest allows 2000"

    hl_skills = skills[:5]
    hl_desc = desc if len(desc) <= 1000 else spec.get("description_short", "").strip()
    hl = BoardPlan("hireloop", form={}, expected={})
    e, p = _band(exp["min"], exp["max"], EXP_BANDS, "years"), _band(pay["min"], pay["max"], PAY_BANDS, "lpa")
    if not e or not p:
        hl.blocked = "the experience or pay range doesn't match one of HireLoop's bands; a person must pick one"
    if not hl_desc or len(hl_desc) > 1000:
        hl.blocked = "the description is over 1000 characters and the spec has no short version"
    if len(skills) > 5:
        hl.notes.append(f"HireLoop takes 5 skills: dropped {', '.join(skills[5:])}")
    if hl_desc != desc:
        hl.notes.append(f"HireLoop takes 1000 characters: used the spec's short description ({len(hl_desc)} characters)")
    hl.form = {"title": spec["title"], "category": spec["category"], "city": spec["city"], "work_mode": spec["work_mode"],
               "experience": e or "", "salary": p or "", "hide_salary": "no" if spec.get("show_salary", True) else "yes",
               "skills": ", ".join(hl_skills), "description": hl_desc}
    hl.expected = {"title": spec["title"], "category": spec["category"], "city": spec["city"], "work_mode": spec["work_mode"],
                   "experience": e or "", "salary": (p or "") if spec.get("show_salary", True) else "Hidden",
                   "skills": ", ".join(hl_skills), "description": hl_desc}
    return {"worknest": wn, "hireloop": hl}


def shown(raw: str) -> dict[str, str]:
    """Values a board's preview or public page shows, by data-field."""
    out = {}
    for name, val in re.findall(r'data-field="([a-z_]+)"[^>]*>(.*?)</(?:dd|h1|div)>', raw, re.S):
        out[name] = html.unescape(re.sub(r"<[^>]+>", "", val)).strip()
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def diff(expected: dict[str, str], page: dict[str, str]) -> list[str]:
    out = []
    for k, want in expected.items():
        got = page.get(k)
        if _norm(got) != _norm(want):
            show = (got or "(missing)")[:60] + ("..." if got and len(got) > 60 else "")
            out.append(f"{k}: shows \"{show}\", spec says \"{want[:60]}{'...' if len(want) > 60 else ''}\"")
    return out
