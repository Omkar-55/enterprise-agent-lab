"""Shared loading and grading for eval sets (JSONL). Standard library only."""
from __future__ import annotations

import json
import re
from pathlib import Path

CATEGORIES = ["happy_path", "edge_case", "adversarial", "out_of_scope", "regression"]
DETERMINISTIC = {"exact", "contains", "not_contains", "regex", "json_fields"}
GRADERS = DETERMINISTIC | {"rubric"}


def load_jsonl(path: Path):
    rows = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"{Path(path).name} line {i}: not valid JSON ({e.msg})") from None
    return rows


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def tokens(text: str):
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


REQUIRED_FIELD = {"exact": "value", "contains": "values", "not_contains": "values", "regex": "pattern",
                  "json_fields": "fields", "rubric": "criteria"}


def check_values(check: dict):
    """The strings a contains/not_contains check looks for; 'value' is accepted for one string."""
    return as_list(check.get("values", check.get("value")))


def check_problem(check: dict):
    """A reason the check cannot be graded as written, or None."""
    kind = check.get("type")
    if kind not in GRADERS:
        return f"unknown check type {kind!r}"
    need = REQUIRED_FIELD[kind]
    if kind in ("contains", "not_contains"):
        return None if check_values(check) else f"{kind} check has no 'values'"
    if need not in check:
        return f"{kind} check has no {need!r}"
    if kind == "regex":
        try:
            re.compile(check["pattern"])
        except re.error as e:
            return f"regex does not compile: {e}"
    return None


def grade_check(check: dict, output: str):
    """Return (passed: bool|None, detail). None means a judge (model or person) is needed."""
    kind = check.get("type")
    out = output or ""
    problem = check_problem(check)
    if problem:
        return False, f"bad check: {problem}"
    if kind == "exact":
        return out.strip() == str(check["value"]).strip(), ""
    if kind == "contains":
        missing = [v for v in check_values(check) if str(v).lower() not in out.lower()]
        return not missing, f"missing {missing}" if missing else ""
    if kind == "not_contains":
        found = [v for v in check_values(check) if str(v).lower() in out.lower()]
        return not found, f"found {found}" if found else ""
    if kind == "regex":
        return bool(re.search(check["pattern"], out, re.I | re.S)), ""
    if kind == "json_fields":
        m = re.search(r"\{.*\}", out, re.S)
        if not m:
            return False, "no JSON object in output"
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            return False, "output JSON does not parse"
        wrong = {k: obj.get(k) for k, v in check["fields"].items() if obj.get(k) != v}
        return not wrong, f"wrong fields {wrong}" if wrong else ""
    if kind == "rubric":
        return None, "needs judge"
    return False, f"unknown check type {kind!r}"
