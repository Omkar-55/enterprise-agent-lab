#!/usr/bin/env python3
"""Incident timeline and postmortem checks.

  timeline - merges events from several sources (alerts, pager, deploys,
             chat) with mixed time zones into one timeline in a display zone,
             finds impact start and recovery from a metric series against the
             SLO threshold, computes time to detect, acknowledge, mitigate and
             resolve, error-budget burn, and the changes made shortly before
             impact (suspected triggers).
  lint     - checks a postmortem draft: required sections, blameless language,
             and action items that have an owner and a due date.

Standard library only.

Usage:
  timeline.py timeline events.csv --metric metric.csv [--slo slo.json] [--format json|md]
  timeline.py lint draft.md
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


_NUM_WITH_COMMAS = re.compile(r"-?\d{1,3}(,\d{2,3})+(\.\d+)?")
_PLAIN_NUM = re.compile(r"\d+(\.\d+)?")
_CURRENCY_MARK = re.compile(r"^(?:rs\.?|inr|usd|\u20b9|\$|\u20ac|\u00a3)\s*", re.I)


class CleanDictReader(csv.DictReader):
    """csv.DictReader for real exports: headers like ' Invoice Date ' become
    'invoice_date', cells are trimmed, grouped numbers like 1,20,000.50 lose
    their commas, (1,200) becomes -1200, a leading currency mark (Rs., INR, a
    rupee or dollar sign) is dropped from amounts, and blank rows and header
    rows repeated mid-file (two exports pasted together) are skipped."""

    @property
    def fieldnames(self):
        names = csv.DictReader.fieldnames.fget(self)
        if not names:
            return names
        return [re.sub(r"[\s\-]+", "_", (h or "").strip().lower()) for h in names]

    @fieldnames.setter
    def fieldnames(self, value):
        csv.DictReader.fieldnames.fset(self, value)

    def __next__(self):
        while True:
            row = super().__next__()
            cells = [v.strip() if isinstance(v, str) else "" for v in row.values()]
            if not any(cells):
                continue
            if [re.sub(r"[\s\-]+", "_", c.lower()) for c in cells[:len(self.fieldnames)]] == self.fieldnames:
                continue
            break
        out = {}
        for k, v in row.items():
            if isinstance(v, str):
                v = v.strip()
                neg = v.startswith("(") and v.endswith(")")
                core = v[1:-1].strip() if neg else v
                bare = _CURRENCY_MARK.sub("", core, count=1).strip()
                if bare != core and (_NUM_WITH_COMMAS.fullmatch(bare) or _PLAIN_NUM.fullmatch(bare)):
                    core = bare
                    v = core if not neg else v
                if _NUM_WITH_COMMAS.fullmatch(core) or (neg and _PLAIN_NUM.fullmatch(core)):
                    v = ("-" if neg else "") + core.replace(",", "")
            out[k] = v
        return out

DEFAULT_SLO = Path(__file__).resolve().parent.parent / "assets" / "slo.json"
REQUIRED_SECTIONS = ["summary", "impact", "timeline", "root cause", "what went well", "what went wrong", "action items"]
BLAME = [r"\bcareless(ly)?\b", r"\bnegligen", r"\bhuman error\b", r"\bshould have known\b", r"\bfailed to\b", r"\bfault\b",
         r"\bblame", r"\bincompeten", r"\bsloppy\b", r"\bstupid\b", r"\bmistake by\b"]


def tz(offset):
    sign = -1 if offset.startswith("-") else 1
    h, m = offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


def parse(ts):
    t = ts.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(t)
    except ValueError:
        dt = None
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%b-%Y %H:%M"):
            try:
                dt = datetime.strptime(t, fmt)
                break
            except ValueError:
                pass
        if dt is None:
            raise ValueError(f"timestamp {ts!r} is not one this script reads; use ISO with an offset, e.g. 2026-12-18T14:06:00+05:30")
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without a time zone: {ts!r}; add Z or an offset")
    return dt.astimezone(timezone.utc)


TYPE_WORDS = {"deployment": "deploy", "release": "deploy", "rollout": "deploy", "config_change": "config", "flag": "feature_flag"}


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in CleanDictReader(f)]
    for r in rows:
        if "type" in r:
            r["type"] = TYPE_WORDS.get(r["type"].lower(), r["type"].lower())  # DEPLOY, deployment and release are one type
    return rows


def build(events, metric_rows, slo):
    disp = tz(slo.get("display_timezone", "+00:00"))
    ev = sorted(({**e, "t": parse(e["timestamp"])} for e in events), key=lambda e: e["t"])
    series = sorted((parse(r["timestamp"]), float(r[slo["metric"]])) for r in metric_rows)
    thr = slo["threshold"]
    bad = [t for t, v in series if v > thr]
    impact_start = bad[0] if bad else None
    recovered = None
    if impact_start:
        need = timedelta(minutes=slo["recovery_minutes"])
        run_start = None
        for t, v in series:
            if t <= impact_start:
                continue
            if v <= thr:
                run_start = run_start or t
                if t - run_start >= need:
                    recovered = run_start
                    break
            else:
                run_start = None
    step = (series[1][0] - series[0][0]) if len(series) > 1 else timedelta(minutes=1)
    bad_minutes = len(bad) * step.total_seconds() / 60

    def first(kind):
        return next((e["t"] for e in ev if e["type"] == kind and (impact_start is None or e["t"] >= impact_start - timedelta(minutes=30))), None)

    detected = first("alert")
    first_report = first("report")
    acked = first("ack")
    mitigated = first("mitigation")
    resolved = first("resolved")
    look = timedelta(minutes=slo["change_lookback_minutes"])
    triggers = [e for e in ev if e["type"] in ("deploy", "config", "feature_flag") and impact_start and impact_start - look <= e["t"] <= impact_start]

    def mins(a, b):
        return round((b - a).total_seconds() / 60, 1) if a and b else None

    budget_minutes = slo["window_days"] * 24 * 60 * (1 - slo["slo_availability"])
    metrics = {
        "impact_start": impact_start, "detected": detected, "first_customer_report": first_report, "acknowledged": acked,
        "mitigated": mitigated, "recovered": recovered, "resolved": resolved,
        "time_to_detect_min": mins(impact_start, detected), "time_to_ack_min": mins(detected, acked),
        "time_to_mitigate_min": mins(impact_start, mitigated), "impact_duration_min": mins(impact_start, recovered),
        "minutes_over_threshold": bad_minutes, "error_budget_minutes": round(budget_minutes, 1),
        "error_budget_burned_pct": round(100 * bad_minutes / budget_minutes, 1) if budget_minutes else None,
    }
    gaps = []
    t = slo.get("targets", {})
    if metrics["time_to_detect_min"] is not None and metrics["time_to_detect_min"] > t.get("detect_minutes", 1e9):
        gaps.append(f"Detection took {metrics['time_to_detect_min']:g} min (target {t['detect_minutes']}).")
    if first_report and detected and first_report < detected:
        gaps.append("Customers reported the problem before monitoring alerted.")
    if metrics["time_to_ack_min"] is not None and metrics["time_to_ack_min"] > t.get("ack_minutes", 1e9):
        gaps.append(f"Page acknowledged after {metrics['time_to_ack_min']:g} min (target {t['ack_minutes']}).")
    if not impact_start:
        gaps.append(f"Metric never crossed {thr}; check the metric and threshold.")
    if mitigated is None:
        gaps.append("No mitigation event in the timeline.")
    if triggers and mitigated and impact_start:
        lag = mins(triggers[-1]["t"], impact_start)
        gaps.append(f"A change went out {lag:g} min before impact; was it watched after rollout?")

    def show(x):
        return x.astimezone(disp).strftime("%Y-%m-%d %H:%M") if isinstance(x, datetime) else x

    timeline = [{"time": show(e["t"]), "source": e["source"], "type": e["type"], "actor": e.get("actor", ""), "text": e["text"]} for e in ev]
    for label, when in (("impact starts (metric over threshold)", impact_start), ("metric recovered", recovered)):
        if when:
            timeline.append({"time": show(when), "source": "metric", "type": "metric", "actor": "", "text": label})
    timeline.sort(key=lambda x: x["time"])
    return {"service": slo["service"], "display_timezone": slo.get("display_timezone"),
            "metrics": {k: show(v) for k, v in metrics.items()},
            "suspected_triggers": [{"time": show(e["t"]), "text": e["text"]} for e in triggers],
            "gaps": gaps, "timeline": timeline}


def lint(md):
    text = md.lower()
    issues = []
    for s in REQUIRED_SECTIONS:
        if not re.search(rf"^#+\s*{re.escape(s)}", text, re.M):
            issues.append({"severity": "high", "issue": f"missing section: {s}"})
    for pat in BLAME:
        for m in re.finditer(pat, text):
            line = text[text.rfind("\n", 0, m.start()) + 1: text.find("\n", m.end())]
            issues.append({"severity": "medium", "issue": f"blaming language '{m.group(0)}': {line.strip()[:90]}"})
    m = re.search(r"^#+\s*action items\s*$(.*?)(^#+\s|\Z)", md, re.M | re.S | re.I)
    if m:
        rows = [l for l in m.group(1).splitlines() if l.strip().startswith("|")][2:]
        if not rows:
            issues.append({"severity": "high", "issue": "action items should be a table: action | owner | due | type"})
        for r in rows:
            cells = [c.strip() for c in r.strip().strip("|").split("|")]
            if len(cells) < 3 or not cells[1] or cells[1].lower() in ("tbd", "-", "team"):
                issues.append({"severity": "high", "issue": f"action without a named owner: {cells[0][:60]}"})
            if len(cells) < 3 or not re.match(r"\d{4}-\d{2}-\d{2}", cells[2] if len(cells) > 2 else ""):
                issues.append({"severity": "high", "issue": f"action without a due date (YYYY-MM-DD): {cells[0][:60]}"})
    score = max(0, 100 - sum(15 if i["severity"] == "high" else 5 for i in issues))
    return {"score": score, "ready": not any(i["severity"] == "high" for i in issues), "issues": issues}


def to_markdown(res):
    m = res["metrics"]
    L = [f"# Incident timeline: {res['service']} (times UTC{res['display_timezone']})", "",
         "| Measure | Value |", "|---|---|",
         f"| Impact start | {m['impact_start']} |", f"| Detected (first alert) | {m['detected']} |",
         f"| Time to detect | {m['time_to_detect_min']} min |", f"| Time to acknowledge | {m['time_to_ack_min']} min |",
         f"| Time to mitigate | {m['time_to_mitigate_min']} min |", f"| Customer impact | {m['impact_duration_min']} min |",
         f"| Error budget burned | {m['error_budget_burned_pct']}% of {m['error_budget_minutes']} min |", ""]
    if res["suspected_triggers"]:
        L += ["**Changes shortly before impact:**", ""] + [f"- {t['time']}: {t['text']}" for t in res["suspected_triggers"]] + [""]
    L += ["**Gaps:**", ""] + ([f"- {g}" for g in res["gaps"]] or ["- none"]) + [""]
    L += ["| Time | Source | Type | Who | What |", "|---|---|---|---|---|"]
    L += [f"| {e['time']} | {e['source']} | {e['type']} | {e['actor']} | {e['text']} |" for e in res["timeline"]]
    return "\n".join(L) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("timeline")
    t.add_argument("events", type=Path)
    t.add_argument("--metric", type=Path, required=True)
    t.add_argument("--slo", type=Path, default=DEFAULT_SLO)
    t.add_argument("--format", choices=["json", "md"], default="json")
    lt = sub.add_parser("lint")
    lt.add_argument("draft", type=Path)
    a = p.parse_args(argv)
    try:
        if a.cmd == "lint":
            res = lint(a.draft.read_text(encoding="utf-8"))
            print(json.dumps(res, indent=2))
            return 0 if res["ready"] else 1
        res = build(read(a.events), read(a.metric), json.loads(a.slo.read_text()))
    except (FileNotFoundError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
