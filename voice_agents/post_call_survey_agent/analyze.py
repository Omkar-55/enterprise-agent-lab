"""Turn a month of survey responses into what an operations head acts on.

    python analyze.py                      # report on samples/responses.csv (offline keyword coder)
    python analyze.py --coder llm          # code verbatims with the LLM instead
    python analyze.py --coder-eval         # how well the coder matches human labels (dev and held-out sets)

Writes reports/survey_report.html and reports/survey_report.json.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

from app.coder import TAXONOMY, KeywordCoder, LLMCoder, owning_team, redact  # noqa: E402
from app.data import TEAMS  # noqa: E402

MIN_N = 20   # below this, don't rank a technician


def nps(scores: list[int]) -> float:
    if not scores:
        return float("nan")
    return round(100 * (sum(s >= 9 for s in scores) - sum(s <= 6 for s in scores)) / len(scores), 1)


def nps_interval(scores: list[int], reps: int = 2000, seed: int = 1) -> tuple[float, float]:
    """90% bootstrap interval, so a 6-response technician isn't ranked as if it were 60."""
    rng = random.Random(seed)
    sims = sorted(nps([rng.choice(scores) for _ in scores]) for _ in range(reps))
    return sims[int(0.05 * reps)], sims[int(0.95 * reps)]


def make_coder(kind: str):
    if kind == "keyword":
        return KeywordCoder()
    from app.llm import load_config, make_client
    cfg = load_config()
    return LLMCoder(make_client(cfg), cfg.model, cfg.extra_body)


def analyse(rows: list[dict], coder) -> dict:
    for r in rows:
        r["nps"], r["csat"] = int(r["nps"]), int(r["csat"])
        r["verbatim"] = redact(r["verbatim"])
        r["codes"] = coder.code(r["verbatim"])
    scores = [r["nps"] for r in rows]
    overall = {"responses": len(rows), "nps": nps(scores), "nps_90": nps_interval(scores),
               "csat_top2_pct": round(100 * sum(r["csat"] >= 4 for r in rows) / len(rows), 1),
               "fixed_first_visit_pct": round(100 * sum(r["resolved"] == "yes" for r in rows) / len(rows), 1),
               "promoters": sum(s >= 9 for s in scores), "passives": sum(7 <= s <= 8 for s in scores),
               "detractors": sum(s <= 6 for s in scores)}

    techs = []
    by_tech = defaultdict(list)
    for r in rows:
        by_tech[r["technician"]].append(r)
    for t, rs in sorted(by_tech.items()):
        sc = [r["nps"] for r in rs]
        lo, hi = nps_interval(sc)
        top = Counter(c for r in rs if r["nps"] <= 6 for c in r["codes"] if TAXONOMY[c]["polarity"] == "negative").most_common(2)
        techs.append({"technician": t, "n": len(rs), "nps": nps(sc), "nps_90": [lo, hi], "enough_data": len(rs) >= MIN_N,
                      "fixed_first_visit_pct": round(100 * sum(r["resolved"] == "yes" for r in rs) / len(rs), 1),
                      "top_complaints": [c for c, _ in top]})
    ranked = [t for t in techs if t["enough_data"]]
    if len(ranked) >= 2:
        worst = min(ranked, key=lambda t: t["nps"])
        others = [r["nps"] for r in rows if r["technician"] != worst["technician"] and by_tech[r["technician"]] and len(by_tech[r["technician"]]) >= MIN_N]
        worst["below_others"] = worst["nps_90"][1] < nps(others)

    # Drivers: how many NPS points each code costs the company. Gap x prevalence ~ points recovered if fixed.
    drivers = []
    for code, spec in TAXONOMY.items():
        with_c = [r["nps"] for r in rows if code in r["codes"]]
        without = [r["nps"] for r in rows if code not in r["codes"]]
        if len(with_c) < 3:
            continue
        gap = nps(with_c) - nps(without)
        drivers.append({"code": code, "polarity": spec["polarity"], "mentions": len(with_c),
                        "share_pct": round(100 * len(with_c) / len(rows), 1), "nps_with": nps(with_c),
                        "nps_without": nps(without), "gap": round(gap, 1),
                        "points_at_stake": round(-gap * len(with_c) / len(rows), 1) if spec["polarity"] == "negative" else None,
                        "owner": TEAMS[spec["team"]]["label"] if spec.get("team") else None})
    drivers.sort(key=lambda d: -(d["points_at_stake"] or -1))

    # Closed loop: who gets a call back, from which team, by when
    queue = []
    for r in rows:
        safety = "safety_concern" in r["codes"]
        if not (r["nps"] <= 6 or r["csat"] <= 2 or r["resolved"] != "yes" or safety):
            continue
        team = owning_team(r["codes"]) if r["codes"] else "customer_care"
        if safety:
            prio = "urgent"
        elif r["resolved"] == "no" and r["nps"] <= 6:
            prio = "high"
        else:
            prio = "normal"
        queue.append({"job_id": r["job_id"], "date": r["date"], "technician": r["technician"], "nps": r["nps"],
                      "team": team, "priority": prio, "consent": r["callback_consent"] == "yes" or safety,
                      "verbatim": r["verbatim"]})
    order = {"urgent": 0, "high": 1, "normal": 2}
    queue.sort(key=lambda q: (order[q["priority"]], q["date"]))
    load = Counter(q["team"] for q in queue if q["consent"])
    return {"overall": overall, "technicians": techs, "drivers": drivers, "callback_queue": queue,
            "callbacks_by_team": dict(load), "no_consent": sum(not q["consent"] for q in queue)}


def coder_eval(coder) -> dict:
    out = {}
    for name in ("verbatims.csv", "verbatims_holdout.csv"):
        tp = fp = fn = exact = 0
        per = defaultdict(lambda: [0, 0, 0])
        rows = list(csv.DictReader((ROOT / "samples" / name).open()))
        for r in rows:
            gold = {c for c in r["gold_codes"].split(";") if c}
            pred = set(coder.code(r["verbatim"]))
            exact += gold == pred
            for c in pred & gold:
                tp += 1; per[c][0] += 1  # noqa: E702
            for c in pred - gold:
                fp += 1; per[c][1] += 1  # noqa: E702
            for c in gold - pred:
                fn += 1; per[c][2] += 1  # noqa: E702
        p = tp / (tp + fp) if tp + fp else 0
        rc = tp / (tp + fn) if tp + fn else 0
        out[name.replace(".csv", "")] = {"items": len(rows), "exact_match_pct": round(100 * exact / len(rows), 1),
                                          "precision": round(p, 2), "recall": round(rc, 2),
                                          "f1": round(2 * p * rc / (p + rc), 2) if p + rc else 0,
                                          "per_code": {c: {"tp": v[0], "fp": v[1], "fn": v[2]} for c, v in sorted(per.items())}}
    return out


def to_html(rep: dict) -> str:
    o, e = rep["overall"], html.escape
    rows_t = "".join(
        f"<tr><td>{e(t['technician'])}</td><td>{t['n']}</td><td>{t['nps']:+.0f}</td><td>{t['nps_90'][0]:+.0f} to {t['nps_90'][1]:+.0f}</td>"
        f"<td>{t['fixed_first_visit_pct']}%</td><td>{e(', '.join(t['top_complaints']) or '-')}</td>"
        f"<td>{'too few responses to rank' if not t['enough_data'] else 'clearly below the rest' if t.get('below_others') else ''}</td></tr>"
        for t in rep["technicians"])
    rows_d = "".join(
        f"<tr><td>{e(d['code'])}</td><td>{d['mentions']}</td><td>{d['nps_with']:+.0f}</td><td>{d['nps_without']:+.0f}</td>"
        f"<td>{'' if d['points_at_stake'] is None else d['points_at_stake']}</td><td>{e(d['owner'] or '')}</td></tr>"
        for d in rep["drivers"])
    rows_q = "".join(
        f"<tr class='{q['priority']}'><td>{q['priority']}</td><td>{e(q['job_id'])}</td><td>{e(q['team'])}</td><td>{q['nps']}</td>"
        f"<td>{'yes' if q['consent'] else 'no'}</td><td>{e(q['verbatim'])}</td></tr>" for q in rep["callback_queue"][:25])
    return f"""<!doctype html><meta charset="utf-8"><title>Post-visit survey report</title>
<style>body{{font:14px system-ui;margin:2rem auto;max-width:1000px;color:#222}}table{{border-collapse:collapse;width:100%;margin:1rem 0}}
td,th{{border-bottom:1px solid #ddd;padding:6px;text-align:left}}.kpi{{display:inline-block;margin-right:2rem}}.kpi b{{font-size:28px;display:block}}
.urgent td{{background:#fde2e2}}.high td{{background:#fff4d6}}</style>
<h1>Post-visit survey: December 2026 (synthetic data)</h1>
<div class="kpi"><b>{o['nps']:+.0f}</b>NPS ({o['nps_90'][0]:+.0f} to {o['nps_90'][1]:+.0f}, 90%)</div>
<div class="kpi"><b>{o['csat_top2_pct']}%</b>satisfied (4-5 of 5)</div>
<div class="kpi"><b>{o['fixed_first_visit_pct']}%</b>fixed first visit</div>
<div class="kpi"><b>{o['responses']}</b>responses</div>
<h2>What's costing NPS</h2><p>Points at stake: roughly how much NPS would rise if that complaint disappeared (gap x share).</p>
<table><tr><th>Reason</th><th>Mentions</th><th>NPS with</th><th>NPS without</th><th>Points at stake</th><th>Owner</th></tr>{rows_d}</table>
<h2>Technicians</h2><table><tr><th>Technician</th><th>n</th><th>NPS</th><th>90% range</th><th>Fixed first visit</th><th>Top complaints</th><th></th></tr>{rows_t}</table>
<h2>Callback queue (first 25 of {len(rep['callback_queue'])})</h2>
<p>{e(', '.join(f"{TEAMS[k]['label']}: {v}" for k, v in rep['callbacks_by_team'].items()))}. {rep['no_consent']} unhappy customers declined a callback.</p>
<table><tr><th>Priority</th><th>Job</th><th>Team</th><th>NPS</th><th>Consent</th><th>Said</th></tr>{rows_q}</table>"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(ROOT / "samples" / "responses.csv"))
    ap.add_argument("--coder", default="keyword", choices=["keyword", "llm"])
    ap.add_argument("--coder-eval", action="store_true")
    a = ap.parse_args()
    coder = make_coder(a.coder)
    if a.coder_eval:
        res = coder_eval(coder)
        for k, v in res.items():
            print(f"{k:22} items {v['items']:3}  exact {v['exact_match_pct']:5}%  precision {v['precision']}  recall {v['recall']}  F1 {v['f1']}")
        return
    rep = analyse(list(csv.DictReader(open(a.file))), coder)
    o = rep["overall"]
    print(f"NPS {o['nps']:+.0f} (90%: {o['nps_90'][0]:+.0f} to {o['nps_90'][1]:+.0f}) from {o['responses']} responses; "
          f"{o['csat_top2_pct']}% satisfied; {o['fixed_first_visit_pct']}% fixed first visit\n")
    print("Biggest drags on NPS")
    for d in [d for d in rep["drivers"] if d["points_at_stake"]][:5]:
        print(f"  {d['code']:24} {d['mentions']:3} mentions   NPS {d['nps_with']:+.0f} vs {d['nps_without']:+.0f}   ~{d['points_at_stake']} points   -> {d['owner']}")
    print("\nTechnicians")
    for t in rep["technicians"]:
        flag = "too few responses to rank" if not t["enough_data"] else "clearly below the rest" if t.get("below_others") else ""
        print(f"  {t['technician']:6} n={t['n']:3}  NPS {t['nps']:+5.0f}  ({t['nps_90'][0]:+.0f} to {t['nps_90'][1]:+.0f})  {', '.join(t['top_complaints']):40} {flag}")
    print(f"\nCallback queue: {len(rep['callback_queue'])} customers; by team {rep['callbacks_by_team']}; {rep['no_consent']} declined")
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    (out / "survey_report.json").write_text(json.dumps(rep, indent=2))
    (out / "survey_report.html").write_text(to_html(rep))
    print(f"\nWrote {out / 'survey_report.html'}")


if __name__ == "__main__":
    sys.exit(main())
