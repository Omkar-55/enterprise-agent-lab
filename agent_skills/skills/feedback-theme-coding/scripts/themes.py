#!/usr/bin/env python3
"""Turn coded survey or feedback comments into theme numbers that hold up.

The model (or a person) assigns codebook themes to each comment. This script
checks the coding against the codebook, then reports for each theme: how many
responses mention it with a 95% Wilson interval, its sentiment mix, the NPS
of the respondents who mention it and its pull on overall NPS, and how its
share differs by segment with a two-proportion test. With --compare, it
measures agreement between two codings of the same responses (for example
model vs a human sample): Cohen's kappa per theme and the responses where
they disagree.

Usage:
  themes.py responses.csv --codebook codebook.json --coding coding.csv
            [--compare human_sample.csv] [--segment-col segment] [--format json|md]

responses.csv: response_id, nps (0-10, optional), comment, plus any segment column
coding.csv:    response_id, themes (separated by ; or |), sentiment (positive|negative|mixed|neutral)
"""
import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.reader(f)
        header = [re.sub(r"[\s\-]+", "_", h.strip().lower()) for h in next(r, [])]
        return [dict(zip(header, [c.strip() for c in row])) for row in r if any(c.strip() for c in row)]


def split_themes(s, keys=(), labels=None):
    """'pricing;reporting', 'Pricing, Reporting' and 'Price and plans | Reports and dashboards' (the codebook
    labels) are the same two themes. A piece that names no theme is kept as written so it is reported."""
    out = []
    for t in re.split(r"[;|,\n]", s or ""):
        if t.strip():
            out.append(messy.match(t, keys, labels) or t.strip().lower())
    return out


def wilson(k, n, z=1.96):
    if n == 0:
        return None, None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(100 * max(0, c - h), 1), round(100 * min(1, c + h), 1)


def nps(scores):
    if not scores:
        return None
    pro = sum(s >= 9 for s in scores)
    det = sum(s <= 6 for s in scores)
    return round(100 * (pro - det) / len(scores), 1)


def two_prop_p(k1, n1, k2, n2):
    if not n1 or not n2:
        return None
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = abs(k1 / n1 - k2 / n2) / se
    return round(math.erfc(z / math.sqrt(2)), 4)


def kappa(a, b):
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return round((po - pe) / (1 - pe), 3) + 0.0 if pe < 1 else 1.0


def analyse(responses, codebook, coding, compare=None, seg_col=None):
    themes = {k.lower(): v for k, v in codebook["themes"].items()}
    labels = {v.get("label", k): k for k, v in themes.items()}
    for rows in (responses, coding, compare or []):
        for r in rows:  # r001 and R001 are the same response
            r["response_id"] = messy.code(r.get("response_id"))
    resp = {r["response_id"]: r for r in responses}
    code = {}
    issues = []
    for c in coding:
        rid = c["response_id"]
        if rid not in resp:
            issues.append({"response_id": rid, "issue": "coded response is not in the responses file"})
            continue
        ts = split_themes(c.get("themes"), themes, labels)
        unknown = [t for t in ts if t not in themes]
        if unknown:
            issues.append({"response_id": rid, "issue": f"themes not in the codebook: {', '.join(unknown)}"})
        code[rid] = {"themes": [t for t in ts if t in themes], "sentiment": (c.get("sentiment") or "").lower()}
    uncoded = [rid for rid in resp if rid not in code or not code[rid]["themes"]]
    n = len(resp)

    def score(rid):
        v = (resp[rid].get("nps") or "").strip()
        if not v:
            return None
        m = re.fullmatch(r"(\d+(?:\.0+)?)\s*(?:/\s*10)?", v)  # 9, 9.0 and 9/10
        if not m or not 0 <= float(m.group(1)) <= 10:
            raise ValueError(f"{rid}: nps {v!r} is not a score from 0 to 10")
        return int(float(m.group(1)))

    all_scores = [s for s in (score(r) for r in resp) if s is not None]
    overall_nps = nps(all_scores)
    segs = sorted({r.get(seg_col, "") for r in responses}) if seg_col else []
    out = []
    for t, meta in themes.items():
        ids = [rid for rid, c in code.items() if t in c["themes"]]
        k = len(ids)
        lo, hi = wilson(k, n)
        sc = [score(r) for r in ids if score(r) is not None]
        rest = [score(r) for r in resp if r not in ids and score(r) is not None]
        sentiments = {}
        for r in ids:
            s = code[r]["sentiment"] or "unknown"
            sentiments[s] = sentiments.get(s, 0) + 1
        row = {"theme": t, "label": meta.get("label", t), "responses": k,
               "share_pct": round(100 * k / n, 1) if n else None, "share_ci95": [lo, hi],
               "sentiment": sentiments,
               "nps_when_mentioned": nps(sc), "nps_without": nps(rest),
               "nps_points_pulled": round(overall_nps - nps(rest), 1) if rest and overall_nps is not None else None,
               "examples": [resp[r]["comment"] for r in ids[:2]]}
        if seg_col and len(segs) >= 2:
            by = {}
            for s in segs:
                members = [rid for rid in resp if resp[rid].get(seg_col, "") == s]
                ks = sum(1 for rid in members if rid in ids)
                by[s] = {"responses": len(members), "mentions": ks,
                         "share_pct": round(100 * ks / len(members), 1) if members else None}
            row["by_segment"] = by
            if len(segs) == 2:
                a, b = by[segs[0]], by[segs[1]]
                row["segment_difference_p"] = two_prop_p(a["mentions"], a["responses"], b["mentions"], b["responses"])
        out.append(row)
    out.sort(key=lambda r: (-r["responses"], r["theme"]))

    agreement = None
    if compare is not None:
        other = {c["response_id"]: set(split_themes(c.get("themes"), themes, labels)) for c in compare}
        both = sorted(r for r in other if r in code)
        per_theme = {}
        for t in themes:
            a = [int(t in code[r]["themes"]) for r in both]
            b = [int(t in other[r]) for r in both]
            if sum(a) + sum(b):
                per_theme[t] = {"kappa": kappa(a, b), "model_only": sum(x and not y for x, y in zip(a, b)),
                                "reference_only": sum(y and not x for x, y in zip(a, b))}
        exact = sum(set(code[r]["themes"]) == other[r] for r in both)
        agreement = {
            "responses_compared": len(both),
            "exact_match_pct": round(100 * exact / len(both), 1) if both else None,
            "per_theme": per_theme,
            "weak_themes": sorted(t for t, v in per_theme.items() if v["kappa"] is not None and v["kappa"] < 0.6),
            "disagreements": [{"response_id": r, "comment": resp[r]["comment"], "coding": sorted(code[r]["themes"]),
                               "reference": sorted(other[r])} for r in both if set(code[r]["themes"]) != other[r]],
        }
    return {"responses": n, "overall_nps": overall_nps, "coded_pct": round(100 * (n - len(uncoded)) / n, 1) if n else None,
            "uncoded": uncoded, "coding_issues": issues, "segments": segs, "themes": out, "agreement": agreement}


def to_md(res):
    L = [f"# Feedback themes: {res['responses']} responses, NPS {res['overall_nps']}, {res['coded_pct']}% coded", "",
         "| Theme | Responses | Share (95% CI) | NPS when mentioned | NPS pull | Segments |", "|---|---|---|---|---|---|"]
    for t in res["themes"]:
        segs = ", ".join(f"{s} {v['share_pct']}%" for s, v in t.get("by_segment", {}).items())
        if t.get("segment_difference_p") is not None and t["segment_difference_p"] < 0.05:
            segs += f" (p={t['segment_difference_p']})"
        ci = t["share_ci95"]
        L.append(f"| {t['label']} | {t['responses']} | {t['share_pct']}% ({ci[0]}-{ci[1]}) | {t['nps_when_mentioned']} | "
                 f"{t['nps_points_pulled']} | {segs} |")
    if res["coding_issues"] or res["uncoded"]:
        L += ["", "**Coding to fix:** " + "; ".join(f"{i['response_id']} {i['issue']}" for i in res["coding_issues"])
              + (f"; uncoded: {', '.join(res['uncoded'])}" if res["uncoded"] else "")]
    a = res["agreement"]
    if a:
        L += ["", f"**Agreement with the reference sample:** {a['responses_compared']} responses, {a['exact_match_pct']}% exact. "
              + "Kappa by theme: " + ", ".join(f"{t} {v['kappa']}" for t, v in a["per_theme"].items())
              + (f". Re-check before reporting: {', '.join(a['weak_themes'])}." if a["weak_themes"] else ".")]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("responses")
    ap.add_argument("--codebook", required=True)
    ap.add_argument("--coding", required=True)
    ap.add_argument("--compare")
    ap.add_argument("--segment-col")
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = analyse(read(a.responses), json.loads(Path(a.codebook).read_text()), read(a.coding),
                      read(a.compare) if a.compare else None, a.segment_col)
    except (OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 1 if res["coding_issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
