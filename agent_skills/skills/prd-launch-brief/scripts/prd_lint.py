#!/usr/bin/env python3
"""Lint a product requirements document (Markdown) for an AI feature.

Checks the things reviewers most often send a PRD back for: missing sections,
placeholders left in, success metrics without a baseline or target, an AI
evaluation plan without a test set size or pass bar, a rollout with no kill
switch, and requirements with no priority. Prints a score and a list of issues,
each with the section it belongs to and a fix.

Standard library only.

Usage:
  prd_lint.py PRD.md [--format json|md] [--min-score 80]
Exit code is 0 when the score is at least --min-score, else 1.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# section key -> (heading keywords, weight if missing, fix)
REQUIRED_SECTIONS = {
    "problem": (["problem", "why now", "background"], 15, "Say who has the problem, how often, and what it costs today."),
    "users": (["user", "persona", "customer"], 8, "Name the primary user and the job they are trying to do."),
    "goals": (["goal", "objective"], 10, "List 2-4 outcomes, each tied to a metric."),
    "non_goals": (["non-goal", "non goal", "out of scope"], 6, "Say what this release will not do, so scope does not creep."),
    "metrics": (["metric", "success", "kpi"], 15, "Add a table with metric, baseline, target and how it is measured."),
    "requirements": (["requirement", "scope", "user stor"], 10, "List requirements with a priority (P0/P1/P2 or Must/Should/Could)."),
    "eval": (["eval", "quality bar", "testing"], 12, "Describe the test set (size, source), the pass bar and who reviews failures."),
    "guardrails": (["guardrail", "failure mode", "safety", "responsible"], 8, "List how the AI can fail and what the product does when it does."),
    "rollout": (["rollout", "launch", "release plan", "go-to-market", "gtm"], 8, "Stage the rollout and name the kill switch."),
    "risks": (["risk", "dependenc"], 4, "List risks with an owner and a mitigation."),
    "open_questions": (["open question", "decision", "unknowns"], 4, "List what is still undecided and who decides by when."),
}
COLUMN_WORDS = {"baseline": ("baseline", "current", "as-is", "as is", "today", "now", "existing", "starting", "before"),
                "target": ("target", "goal", "to-be", "to be", "desired", "aim", "after")}
NOT_USERS = ("user stor", "user journey", "user flow", "customer journey", "user experience", "ux")
PLACEHOLDER_RE = re.compile(r"\b(TBD|TODO|XXX|FIXME|lorem ipsum)\b|<[^<>\n]{2,40}>", re.I)
NUMBER_RE = re.compile(r"\d")
PRIORITY_RE = re.compile(r"\b(P0|P1|P2|P3|must|should|could|won't)\b", re.I)


_ALL_KEYWORDS = None


def _keywords():
    global _ALL_KEYWORDS
    if _ALL_KEYWORDS is None:
        _ALL_KEYWORDS = [k for kw, _, _ in REQUIRED_SECTIONS.values() for k in kw] + ["who it", "who is it", "audience", "who we"]
    return _ALL_KEYWORDS


def _plain_heading(line: str, prev: str, nxt: str):
    """A heading written without markdown, judged by its shape: a short line standing alone after a blank line
    (or at the start) that names a PRD section, written as 'Problem:', 'PROBLEM', '1) Problem', '2. Users', with
    an icon in front, underlined with --- or ===, or with a blank line after it. Returns the heading text or None."""
    raw = line.strip()
    if not raw or prev.strip() or raw.startswith(("|", ">", "-", "*", "+", "`")):
        return None
    underlined = bool(re.match(r"^[-=]{3,}$", nxt.strip()))
    numbered = bool(re.match(r"^(\d{1,2}|[A-Za-z])[.)]\s", raw))
    t = re.sub(r"^(\d{1,2}|[A-Za-z])[.)]\s+", "", raw)          # 1) or 2. or a)
    t = re.sub(r"^[^\w(]+\s*", "", t)                          # an icon or symbol in front
    colon = t.endswith(":")
    t = t.rstrip(":").strip()
    if not t or len(t) > 60 or len(t.split()) > 8 or t.endswith((".", "?", "!", ",")):
        return None
    if not (underlined or numbered or colon or t.isupper() or not nxt.strip()):
        return None
    low = t.lower()
    return t if any(k in low for k in _keywords()) else None


def split_sections(md: str):
    """Return list of (heading, level, body) for ## and deeper headings. Also reads headings pasted without
    markdown: a line that is only bold text, and short section-name lines judged by their shape (see _plain_heading)."""
    sections, cur, level, buf = [], "_preamble", 0, []
    in_code = False
    lines = md.splitlines()
    skip_next = False
    for n, line in enumerate(lines):
        if skip_next:
            skip_next = False
            continue
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,4})\s+(.*)$", line)
        # a line that is only bold text, up to eight words, is a heading in documents pasted from a doc editor
        b = None if in_code or m else re.match(r"^\s*(\*\*|__)([^*_]{2,80}?)\1\s*:?\s*$", line)
        if b and len(b.group(2).split()) > 8:
            b = None
        plain = None
        if not (in_code or m or b):
            prev = lines[n - 1] if n else ""
            nxt = lines[n + 1] if n + 1 < len(lines) else ""
            plain = _plain_heading(line, prev, nxt)
            if plain and re.match(r"^[-=]{3,}\s*$", nxt.strip()):
                skip_next = True
        if m or b or plain:
            sections.append((cur, level, "\n".join(buf)))
            if m:
                cur, level = m.group(2).strip(), len(m.group(1))
            elif b:
                cur, level = b.group(2).strip().rstrip(":"), 2
            else:
                cur, level = plain, 2
            buf = []
        else:
            buf.append(line)
    sections.append((cur, level, "\n".join(buf)))
    return sections


def find_section(sections, keywords):
    for heading, level, body in sections:
        h = heading.lower()
        if level >= 2 and any(k in h for k in keywords):
            return heading, body
    return None, None


def table_rows(body: str):
    rows = [l for l in body.splitlines() if l.strip().startswith("|")]
    if len(rows) < 3:
        return None, []
    header = [c.strip().lower() for c in rows[0].strip().strip("|").split("|")]
    data = []
    for r in rows[2:]:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        data.append(dict(zip(header, cells)))
    return header, data


def lint(md: str):
    sections = split_sections(md)
    issues = []

    def issue(section, severity, message, fix, points):
        issues.append({"section": section, "severity": severity, "message": message, "fix": fix, "points": points})

    found = {}
    for key, (kw, weight, fix) in REQUIRED_SECTIONS.items():
        heading, body = find_section(sections, kw)
        # "User stories", "User flows" and the like describe what users do; they do not name the user
        if key == "users":
            heading, body = find_section([x for x in sections if not any(w in x[0].lower() for w in NOT_USERS)],
                                         kw + ["who it", "who is it", "audience", "who we"])
        # "non-goals" headings also contain "goal"; make goals skip them.
        if key == "goals" and heading and any(n in heading.lower() for n in ("non-goal", "non goal")):
            heading, body = None, None
            for h, lvl, b in sections:
                hl = h.lower()
                if lvl >= 2 and ("goal" in hl or "objective" in hl) and "non" not in hl:
                    heading, body = h, b
                    break
        if heading is None:
            issue(key, "high", f"Missing section: {key.replace('_', ' ')}", fix, weight)
        elif len(body.split()) < 8:
            issue(key, "medium", f"Section '{heading}' is nearly empty", fix, weight // 2)
        found[key] = (heading, body or "")

    for m in PLACEHOLDER_RE.finditer(md):
        issue("document", "medium", f"Placeholder left in: '{m.group(0)}'", "Replace it with a decision, or move it to Open questions with an owner.", 3)

    heading, body = found.get("metrics", (None, ""))
    if heading:
        header, rows = table_rows(body)
        if not rows:
            issue("metrics", "high", "Success metrics are not in a table", REQUIRED_SECTIONS["metrics"][2], 8)
        else:
            for col in ("baseline", "target"):
                if not any(any(w in h for w in COLUMN_WORDS[col]) for h in header):
                    issue("metrics", "high", f"Metrics table has no '{col}' column", REQUIRED_SECTIONS["metrics"][2], 6)
            for r in rows:
                name = next(iter(r.values()), "?")
                for col in ("baseline", "target"):
                    val = next((v for h, v in r.items() if any(w in h for w in COLUMN_WORDS[col])), "")
                    if col == "baseline" and val.lower() in ("n/a", "new", "none yet"):
                        continue  # a brand-new metric has no baseline yet
                    if val and not NUMBER_RE.search(val):
                        issue("metrics", "medium", f"Metric '{name}' has a {col} with no number: '{val}'", "Give a number, even an estimate marked as one.", 3)
            if not any("guardrail" in (next(iter(r.values()), "")).lower() or "counter" in (next(iter(r.values()), "")).lower() for r in rows) \
                    and "guardrail" not in body.lower() and "counter-metric" not in body.lower():
                issue("metrics", "low", "No guardrail or counter-metric", "Add one metric that must not get worse (e.g. complaint rate, latency, cost per task).", 2)

    heading, body = found.get("eval", (None, ""))
    if heading:
        b = body.lower()
        if not re.search(r"\d[\d,]*\s+(?:[a-z-]+\s+){0,3}(cases|examples|conversations|tickets|samples|prompts|items|records|queries|questions|utterances|chats|emails|messages|scenarios|tests|responses|interactions|searches|documents|disputes|calls|transactions|statements|images|pairs|tasks)\b", b):
            issue("eval", "high", "Eval plan does not say how big the test set is", "State the number of test cases and where they come from.", 5)
        if not re.search(r"\d+(\.\d+)?\s*%|pass (bar|rate|threshold)|threshold", b):
            issue("eval", "high", "Eval plan has no pass bar", "Say the score that must be met before launch, e.g. '>= 92% correct on the golden set'.", 5)
        if not re.search(r"human|reviewer|annotat|label|sme|expert", b):
            issue("eval", "medium", "Eval plan has no human review step", "Say who reviews failures and how often.", 3)
        if not re.search(r"regress|every release|\bci\b|nightly|weekly|online|production|re-?run|on every \w+ (or \w+ )*change|each release|deploy", b):
            issue("eval", "low", "Eval plan does not say when it re-runs", "Re-run on every model or prompt change, and sample production weekly.", 2)

    heading, body = found.get("rollout", (None, ""))
    if heading:
        b = body.lower()
        if not re.search(r"\d+\s*%|pilot|beta|internal|dogfood|stage|phase|wave", b):
            issue("rollout", "medium", "Rollout is not staged", "Add stages (internal, pilot, % of traffic) with exit criteria.", 3)
        if not re.search(r"kill switch|rollback|roll back|feature flag|disable", b):
            issue("rollout", "high", "No kill switch or rollback", "Name the flag or switch that turns the AI path off, and who can use it.", 4)

    heading, body = found.get("requirements", (None, ""))
    if heading and not PRIORITY_RE.search(body):
        issue("requirements", "medium", "Requirements have no priority", "Tag each requirement P0/P1/P2 or Must/Should/Could.", 3)

    heading, body = found.get("problem", (None, ""))
    if heading and len(body.split()) > 300:
        issue("problem", "low", f"Problem section is long ({len(body.split())} words)", "Cut to the evidence a reviewer needs; move the rest to an appendix.", 1)

    score = max(0, 100 - sum(i["points"] for i in issues))
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: (order[i["severity"]], i["section"]))
    return {
        "score": score,
        "grade": "ready for review" if score >= 85 else ("needs work" if score >= 60 else "not ready"),
        "sections_found": {k: v[0] for k, v in found.items()},
        "issues": issues,
    }


def to_markdown(res, name):
    L = [f"# PRD lint: {name}", "", f"**Score:** {res['score']}/100 ({res['grade']})", ""]
    if not res["issues"]:
        L.append("No issues found.")
    else:
        L += ["| Severity | Section | Issue | Fix |", "|---|---|---|---|"]
        L += [f"| {i['severity']} | {i['section']} | {i['message']} | {i['fix']} |" for i in res["issues"]]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prd", type=Path)
    p.add_argument("--format", choices=["json", "md"], default="json")
    p.add_argument("--min-score", type=int, default=85)
    a = p.parse_args(argv)
    try:
        md = a.prd.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"error: no such file: {a.prd}", file=sys.stderr)
        return 2
    res = lint(md)
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res, a.prd.name))
    return 0 if res["score"] >= a.min_score else 1


if __name__ == "__main__":
    sys.exit(main())
