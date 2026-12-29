#!/usr/bin/env python3
"""Does the right skill fire? A held-out test of skill triggering.

An agent picks a skill only from its name and description. This script gives a
model the catalog of skill descriptions (as an agent sees them), then one user
request at a time, and asks which skill it would load, or none. The 100
requests in trigger_cases.jsonl were written in users' own words after the
descriptions, and were not used to tune them: 84 should fire a named skill
and 16 are near misses where no skill should fire.

Reports accuracy, how often a skill fires when none should, how often the
right skill is missed, recall per skill and the most common confusions.

Usage:
  python3 harness/trigger_eval.py --provider openrouter [--model deepseek/deepseek-v4.1-flash]
  python3 harness/trigger_eval.py --provider mock      # keyword-overlap baseline, offline

Keys come from agent_skills/.env (OPENROUTER_API_KEY or DEEPSEEK_API_KEY), as
for skill_eval.py. Results go to eval_results/.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_eval import PROVIDERS, ROOT, ChatClient, load_env, skill_catalog  # noqa: E402

CASES = Path(__file__).resolve().parent / "trigger_cases.jsonl"
SYSTEM = (
    "You are an AI agent. You have the skills listed below; each skill has a name and a description of when to use it. "
    "For the user's request, decide whether to load exactly one skill. Load a skill only if its description fits the "
    "request; otherwise answer none. Reply with JSON only: {\"skill\": \"<skill name>\"} or {\"skill\": \"none\"}."
)
STOP = set("a an and are as at be by can do does for from has have how i if in is it its me my of on or our over "
           "should so that the their them they this to us use want we what when where which who why will with would "
           "you your here there these those any each than then into out about".split())


def catalog_text(cat):
    return "\n".join(f"- {n}: {d}" for n, d in cat)


def parse_choice(text, names):
    m = re.search(r"\{.*?\}", text or "", re.S)
    if m:
        try:
            v = str(json.loads(m.group(0)).get("skill", "")).strip().lower()
            return v if v in names or v == "none" else f"invalid:{v}"
        except json.JSONDecodeError:
            pass
    t = (text or "").lower()
    hits = [n for n in names if n in t]
    return hits[0] if len(hits) == 1 else ("none" if "none" in t else "invalid")


def tokens(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2]


class KeywordBaseline:
    """No model: cosine overlap between request and description words. It shows
    how far plain keyword matching gets, and keeps the harness testable offline."""

    def __init__(self, cat, threshold=0.12):
        self.cat, self.threshold = cat, threshold
        docs = {n: Counter(tokens(n.replace("-", " ") + " " + d)) for n, d in cat}
        df = Counter(w for c in docs.values() for w in c)
        self.idf = {w: math.log((1 + len(docs)) / (1 + df[w])) + 1 for w in df}
        self.vec = {n: self._weight(c) for n, c in docs.items()}

    def _weight(self, c):
        v = {w: tf * self.idf.get(w, 0) for w, tf in c.items() if w in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / norm for w, x in v.items()}

    def choose(self, request):
        q = self._weight(Counter(tokens(request)))
        scores = {n: sum(q.get(w, 0) * x for w, x in v.items()) for n, v in self.vec.items()}
        best = max(scores, key=scores.get)
        return best if scores[best] >= self.threshold else "none"


def score(rows):
    n = len(rows)
    correct = sum(r["choice"] == r["expect"] for r in rows)
    none_cases = [r for r in rows if r["expect"] == "none"]
    skill_cases = [r for r in rows if r["expect"] != "none"]
    per_skill = {}
    for r in skill_cases:
        s = per_skill.setdefault(r["expect"], {"cases": 0, "hit": 0})
        s["cases"] += 1
        s["hit"] += r["choice"] == r["expect"]
    fired_on = Counter(r["choice"] for r in rows if r["choice"] not in ("none",) and not r["choice"].startswith("invalid"))
    precision = {}
    for skill, k in fired_on.items():
        right = sum(1 for r in rows if r["choice"] == skill and r["expect"] == skill)
        precision[skill] = round(right / k, 3)
    confusions = Counter((r["expect"], r["choice"]) for r in rows if r["choice"] != r["expect"])
    return {
        "cases": n,
        "accuracy": round(correct / n, 3) if n else None,
        "false_trigger_rate": round(sum(r["choice"] != "none" for r in none_cases) / len(none_cases), 3) if none_cases else None,
        "missed_rate": round(sum(r["choice"] == "none" for r in skill_cases) / len(skill_cases), 3) if skill_cases else None,
        "wrong_skill_rate": round(sum(r["choice"] not in ("none", r["expect"]) for r in skill_cases) / len(skill_cases), 3) if skill_cases else None,
        "invalid_answers": sum(r["choice"].startswith("invalid") for r in rows),
        "recall_by_skill": {k: round(v["hit"] / v["cases"], 3) for k, v in sorted(per_skill.items())},
        "precision_by_skill": dict(sorted(precision.items())),
        "top_confusions": [{"expected": a, "chose": b, "count": c} for (a, b), c in confusions.most_common(10)],
    }


def to_md(res, label):
    s = res["summary"]

    def pc(x):
        return "n/a" if x is None else f"{x:.0%}"
    L = [f"# Skill triggering: {label}, {res['run_at']}", "",
         f"{s['cases']} requests. Accuracy {pc(s['accuracy'])}; fired when none should {pc(s['false_trigger_rate'])}; "
         f"missed the right skill {pc(s['missed_rate'])}; picked the wrong skill {pc(s['wrong_skill_rate'])}; "
         f"invalid answers {s['invalid_answers']}.", ""]
    weak = {k: v for k, v in s["recall_by_skill"].items() if v < 1}
    if weak:
        L += ["**Skills that did not fire every time:** " + ", ".join(f"{k} {v:.0%}" for k, v in weak.items()), ""]
    if s["top_confusions"]:
        L += ["| Expected | Chose | Count |", "|---|---|---|"]
        L += [f"| {c['expected']} | {c['chose']} | {c['count']} |" for c in s["top_confusions"]]
    return "\n".join(L)


def main(argv=None):
    load_env(ROOT / ".env")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", default=os.environ.get("SKILL_EVAL_PROVIDER", "openrouter"), choices=[*PROVIDERS, "mock"])
    ap.add_argument("--model", default=os.environ.get("SKILL_EVAL_MODEL", "deepseek/deepseek-v4.1-flash"))
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--limit", type=int, help="only the first N cases (a quick smoke run)")
    ap.add_argument("--out", type=Path, default=ROOT / "eval_results")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args(argv)

    cat = skill_catalog()
    names = {n for n, _ in cat}
    cases = [json.loads(l) for l in a.cases.read_text().splitlines() if l.strip()]
    if a.limit:
        cases = cases[: a.limit]
    bad = [c["id"] for c in cases if c["expect"] != "none" and c["expect"] not in names]
    if bad:
        sys.exit(f"cases expect skills that don't exist: {bad}")

    if a.provider == "mock":
        base = KeywordBaseline(cat)
        pick = lambda req: base.choose(req)  # noqa: E731
        label = "keyword baseline (no model)"
    else:
        client = ChatClient(a.provider, a.model)
        sys_msg = SYSTEM + "\n\nSkills:\n" + catalog_text(cat)

        def pick(req):
            msg, _ = client.chat([{"role": "system", "content": sys_msg}, {"role": "user", "content": req}])
            return parse_choice(msg.get("content", ""), names)
        label = f"{a.model} via {a.provider}"

    rows = []
    for c in cases:
        try:
            choice = pick(c["request"])
        except RuntimeError as e:
            choice = "invalid:error"
            print(f"  {c['id']}: {e}", file=sys.stderr)
        rows.append({**c, "choice": choice})
        mark = "ok " if choice == c["expect"] else "XX "
        print(f"{mark}{c['id']:<32} expected {c['expect']:<28} chose {choice}", flush=True)

    res = {"run_at": f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", "model": label, "summary": score(rows), "rows": rows}
    md = to_md(res, label)
    print("\n" + md)
    if not a.no_save:
        a.out.mkdir(parents=True, exist_ok=True)
        stem = a.out / f"trigger_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{a.provider}"
        stem.with_suffix(".json").write_text(json.dumps(res, indent=2))
        stem.with_suffix(".md").write_text(md + "\n")
        print(f"\nsaved to {stem}.json and .md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
