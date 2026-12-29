"""Control tests, in plain code, on values the agent read from admin consoles.

The agent reports each setting and each user row with the page it came from. Before any test runs,
`ground_*` re-reads that page (same session, no browser) and checks the reported values are really
what the page shows. A value that isn't becomes "not evidenced": the control can't pass or fail on it.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml


@dataclass
class Check:
    control: str
    name: str
    refs: str
    owner: str
    app: str
    what: str          # the setting key, or users:dormant / users:admins
    rule: dict
    result: str = "not evidenced"   # pass, fail, not evidenced
    observed: str = ""
    detail: str = ""
    evidence_url: str = ""


@dataclass
class Catalog:
    as_of: date
    checks: list[Check] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path, as_of: date | None = None) -> "Catalog":
        raw = yaml.safe_load(path.read_text())
        cat = cls(as_of or raw["as_of"])
        for c in raw["controls"]:
            for chk in c["checks"]:
                what = chk.get("setting") or f"users:{chk['users']}"
                cat.checks.append(Check(c["id"], c["name"], c["refs"], c["owner"], chk["app"], what, chk["rule"]))
        return cat

    def settings_needed(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for c in self.checks:
            if not c.what.startswith("users:"):
                out.setdefault(c.app, [])
                if c.what not in out[c.app]:
                    out[c.app].append(c.what)
        return out


# ----------------------------------------------------------------------------- grounding

def shown_values(raw: str) -> set[str]:
    """What a person sees as a value on the page: field values, selected options, and table / summary cells."""
    vals = set(re.findall(r'<input[^>]*\bvalue="([^"]*)"', raw))
    vals |= set(re.findall(r"<option selected>([^<]+)</option>", raw))
    vals |= set(re.findall(r"<(?:dd|td)>([^<]*)</(?:dd|td)>", raw))
    return {html.unescape(v).strip().lower() for v in vals}


def table_rows(raw: str) -> list[tuple[str, ...]]:
    return [tuple(html.unescape(c).strip() for c in re.findall(r"<td>([^<]*)</td>", tr))
            for tr in re.findall(r"<tr>(.*?)</tr>", raw, re.S) if "<td>" in tr]


def ground_setting(value: str, raw: str) -> str | None:
    if value.strip().lower() not in shown_values(raw):
        return f"'{value}' is not a value shown on the page"
    return None


def ground_users(rows: list[dict], raw: str) -> list[str]:
    page_rows = {(r[1].lower(), r[2], r[3], r[4]) for r in table_rows(raw) if len(r) >= 5}
    problems = []
    for row in rows:
        key = (row.get("email", "").lower(), row.get("role", ""), row.get("last", ""), row.get("status", ""))
        if key not in page_rows:
            problems.append(f"row {key} does not match the page")
    m = re.search(r"(\d+) (?:users|members)", raw)
    if m and len({r.get("email", "").lower() for r in rows}) != int(m.group(1)):
        problems.append(f"recorded {len(rows)} rows, the page shows {m.group(1)}")
    return problems


# ----------------------------------------------------------------------------- tests

def number(value: str) -> int | None:
    m = re.search(r"\d+", value or "")
    return int(m.group()) if m else None


def parse_day(s: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d/%m/%Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def evaluate(cat: Catalog, settings: dict, users: dict) -> None:
    """settings: {(app, key): {"value", "url"}} grounded; users: {app: {"rows", "url"}} grounded. Updates checks in place."""
    for c in cat.checks:
        if c.what.startswith("users:"):
            got = users.get(c.app)
            if not got:
                c.detail = "user list not evidenced"
                continue
            c.evidence_url = got["url"]
            active = [r for r in got["rows"] if r.get("status", "").lower() == "active"]
            if c.what == "users:dormant":
                cutoff = cat.as_of - timedelta(days=c.rule.get("days", 90))
                undated = [r for r in active if parse_day(r.get("last", "")) is None]
                if undated:
                    c.detail = f"can't read the last-use date for {', '.join(r['email'] for r in undated)}"
                    continue
                hits = [r for r in active if parse_day(r["last"]) < cutoff]
                c.observed = f"{len(hits)} dormant of {len(active)} active"
                c.detail = "; ".join(f"{r['name']} <{r['email']}> last used {r['last']}" for r in hits)
            else:
                hits = [r for r in active if r.get("role", "").lower() == "admin"]
                c.observed = f"{len(hits)} admins"
                c.detail = ", ".join(r["name"] for r in hits)
            c.result = "pass" if len(hits) <= c.rule["max"] else "fail"
            continue
        got = settings.get((c.app, c.what))
        if not got:
            c.detail = "setting not evidenced"
            continue
        c.evidence_url, c.observed = got["url"], got["value"]
        r = c.rule
        if "one_of" in r:
            ok = got["value"].strip().lower() in [v.lower() for v in r["one_of"]]
        else:
            n = number(got["value"])
            if n is None:
                c.detail = f"no number in '{got['value']}'"
                continue
            ok = (("min" not in r) or n >= r["min"]) and (("max" not in r) or n <= r["max"])
        c.result = "pass" if ok else "fail"


def expected_text(c: Check) -> str:
    r = c.rule
    if c.what == "users:dormant":
        return f"no active account unused > {r.get('days', 90)} days"
    if c.what == "users:admins":
        return f"at most {r['max']} admins"
    if "one_of" in r:
        return " or ".join(r["one_of"])
    return " and ".join(x for x in ([f">= {r['min']}"] if "min" in r else []) + ([f"<= {r['max']}"] if "max" in r else []))
