#!/usr/bin/env python3
"""Release notes from merged pull requests, and a lint for the final text.

  prepare - groups merged PRs into Breaking changes, New, Improved, Fixed and
            Security; leaves out internal work (chores, refactors, dependency
            bumps) unless labelled customer-facing; pulls each PR's
            "Release note:" and "Migration:" text; lists customer-facing PRs
            that have no release-note text and breaking changes with no
            migration step. Prints a draft for a person to finish.
  lint    - checks the finished notes: no internal references (PR numbers,
            ticket keys, branch names, internal words like refactor or bump),
            every breaking change says what the customer must do and by when,
            bullets short enough to scan, version and date in the heading.

Standard library only.

Usage:
  release_notes.py prepare merged_prs.json --version 2.14.0 --date 2026-12-23 [--format json|md]
  release_notes.py lint notes.md
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

SECTIONS = [("breaking", "Breaking changes"), ("security", "Security"), ("feature", "New"),
            ("performance", "Improved"), ("enhancement", "Improved"), ("bug", "Fixed")]
INTERNAL_LABELS = {"chore", "refactor", "dependencies", "ci", "internal", "test", "docs-internal"}
INTERNAL_WORDS = [  # (pattern, case-insensitive?)
    (r"#\d+\b", False), (r"\b[A-Z][A-Z0-9]+-\d+\b", False), (r"\bCI\b", False),
    (r"\brefactor", True), (r"\bbump(ed)?\b", True), (r"\bchore\b", True), (r"\b(feature|fix|hotfix)/[\w-]+", True),
    (r"\bmerged? (a )?(pr|pull request)", True), (r"\bunit tests?\b", True)]


def section_of(labels):
    for key, title in SECTIONS:
        if key in labels:
            return title
    return "Improved"


def extract(body, tag):
    words = r"[\s\-_]*".join(re.escape(w) for w in tag.split())
    body = (body or "").replace("\r\n", "\n")  # "Release note:", "release notes -" and "Release Note –" all count
    m = re.search(rf"^\s*{words}s?\s*[:\-\u2013\u2014]\s*(.+?)(?:\n\s*\n|\Z)", body, re.M | re.S | re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


LABEL_ALIASES = {"breaking_change": "breaking", "breaking_changes": "breaking", "feat": "feature", "new_feature": "feature",
                 "fix": "bug", "bugfix": "bug", "bug_fix": "bug", "perf": "performance", "improvement": "enhancement",
                 "deps": "dependencies", "dependency": "dependencies", "customer_facing": "customer-facing",
                 "user_facing": "customer-facing", "external": "customer-facing"}


def label(l):
    """A label by what it means: type: bug, kind/bug, Bug and a bug emoji label are all bug; Breaking Change is
    breaking; area/customer-facing is customer-facing. A label that names none of these is kept as written."""
    t = str(l).strip().lower()
    t = re.split(r"[:/]", t)[-1]  # drop a prefix like type: or kind/
    t = messy.snake(re.sub(r"[^\w\s-]", " ", t))  # drop emoji and punctuation
    if not t:
        return str(l).strip().lower()
    return LABEL_ALIASES.get(t, t.replace("_", "-") if t.replace("_", "-") in ("customer-facing", "docs-internal") else t)


def normalise(pr):
    """A PR as exports write it: number "#812", labels Bug or Customer Facing, merge date day first."""
    pr = dict(pr)
    n = str(pr["number"]).strip().lstrip("#")
    if not n.isdigit():
        raise ValueError(f"PR number {pr['number']!r} is not a number")
    pr["number"] = int(n)
    pr["labels"] = [label(l) for l in pr.get("labels", [])]
    pr["merged_on"] = messy.parse_date(pr.get("merged_at"), f"PR {n} merged_at")
    return pr


def prepare(prs, version, date):
    groups, internal, warnings = {}, [], []
    prs = [normalise(p) for p in prs]
    for pr in sorted(prs, key=lambda p: (p["merged_on"] is None, p["merged_on"] or "", p["number"])):
        labels = {l.lower() for l in pr.get("labels", [])}
        customer = "customer-facing" in labels or not (labels & INTERNAL_LABELS)
        if not customer:
            internal.append({"number": pr["number"], "title": pr["title"]})
            continue
        note = extract(pr.get("body"), "Release note")
        migration = extract(pr.get("body"), "Migration")
        sec = section_of(labels)
        if not note:
            warnings.append(f"PR {pr['number']} ({pr['title']}) is customer-facing but has no 'Release note:' text; ask the author.")
        if sec == "Breaking changes" and not migration:
            warnings.append(f"PR {pr['number']} ({pr['title']}) is breaking but has no 'Migration:' step or deadline.")
        groups.setdefault(sec, []).append({"number": pr["number"], "title": pr["title"], "note": note, "migration": migration})
    order = [t for _, t in SECTIONS]
    ordered = {t: groups[t] for t in dict.fromkeys(order) if t in groups}
    return {"version": version, "date": date, "sections": ordered, "left_out_internal": internal, "warnings": warnings}


def draft(res):
    L = [f"# Release {res['version']} ({res['date']})", ""]
    for sec, items in res["sections"].items():
        L += [f"## {sec}", ""]
        for it in items:
            text = it["note"] or f"TODO: write a customer-facing line for: {it['title']}"
            L.append(f"- {text}")
            if sec == "Breaking changes":
                L.append(f"  - **What you need to do:** {it['migration'] or 'TODO: migration step and deadline'}")
        L.append("")
    return "\n".join(L)


def lint(md):
    issues = []
    if not re.search(r"^#\s+.*\d+\.\d+(\.\d+)?.*\d{4}-\d{2}-\d{2}", md, re.M):
        issues.append({"severity": "high", "issue": "heading should carry the version and the date (YYYY-MM-DD)"})
    for pat, ci in INTERNAL_WORDS:
        for m in re.finditer(pat, md, re.I if ci else 0):
            line = md[md.rfind("\n", 0, m.start()) + 1: md.find("\n", m.end()) if md.find("\n", m.end()) != -1 else len(md)]
            issues.append({"severity": "medium", "issue": f"internal reference '{m.group(0)}' in: {line.strip()[:80]}"})
    if "TODO" in md:
        issues.append({"severity": "high", "issue": "TODO left in the notes"})
    m = re.search(r"^##\s*breaking changes\s*$(.*?)(^##\s|\Z)", md, re.M | re.S | re.I)
    if m:
        bullets = [l for l in m.group(1).splitlines() if re.match(r"^- ", l)]
        actions = len(re.findall(r"what you need to do", m.group(1), re.I))
        if actions < len(bullets):
            issues.append({"severity": "high", "issue": f"{len(bullets) - actions} breaking change(s) without a 'What you need to do' line"})
        if not re.search(r"\b(by|until|before|from)\b.*\d", m.group(1), re.I):
            issues.append({"severity": "medium", "issue": "breaking changes give no date or deadline"})
    for l in md.splitlines():
        if re.match(r"^\s*- ", l) and len(l.split()) > 40:
            issues.append({"severity": "low", "issue": f"long bullet ({len(l.split())} words): {l.strip()[:60]}..."})
    return {"ready": not any(i["severity"] == "high" for i in issues), "issues": issues}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("prepare")
    pr.add_argument("prs", type=Path)
    pr.add_argument("--version", required=True)
    pr.add_argument("--date", required=True)
    pr.add_argument("--format", choices=["json", "md"], default="json")
    lt = sub.add_parser("lint")
    lt.add_argument("notes", type=Path)
    a = p.parse_args(argv)
    try:
        if a.cmd == "lint":
            res = lint(a.notes.read_text(encoding="utf-8"))
            print(json.dumps(res, indent=2))
            return 0 if res["ready"] else 1
        res = prepare(messy.read_json(a.prs), a.version, a.date)
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.format == "md":
        print(draft(res))
        print("<!-- warnings -->")
        print("\n".join(f"<!-- {w} -->" for w in res["warnings"]))
    else:
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
