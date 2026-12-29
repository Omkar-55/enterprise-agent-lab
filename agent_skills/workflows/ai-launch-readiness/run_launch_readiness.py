#!/usr/bin/env python3
"""AI launch readiness: one go / no-go from four skills' checks.

Before an AI feature leaves pilot, product, engineering, finance and the
business each check something different. This workflow runs those checks with
existing skills and puts them on one page:

  prd                  prd-launch-brief      the PRD's lint score and open issues
  answer_quality       eval-case-writer      eval pass rate and critical failures
  retrieval            rag-retrieval-eval    hit rate at k, overall and per question type
  cost                 llm-cost-latency      monthly cost at launch scale against budget
  latency_reliability  llm-cost-latency      p95 latency and success rate of the feature

Each gate passes or fails against launch_criteria.json. A failed blocking gate
means no go; failed non-blocking gates become launch conditions.

Usage:
  run_launch_readiness.py [--data DIR] [--format json|md]
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"


def run_skill(skill, script, args, ok=(0, 1)):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args, "--format", "json"],
                       capture_output=True, text=True)
    if p.returncode not in ok or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def gate(name, passed, blocking, evidence, fix=None, owner=None):
    return {"gate": name, "status": "pass" if passed else "fail", "blocking": blocking,
            "evidence": evidence, "fix": None if passed else fix, "owner": None if passed else owner}


def readiness(data):
    crit = json.loads((data / "launch_criteria.json").read_text())
    g = crit["gates"]
    out = []

    lint = run_skill("prd-launch-brief", "prd_lint.py", [str(data / "prd.md")])
    high = [i for i in lint["issues"] if i["severity"] == "high"]
    out.append(gate("prd", lint["score"] >= g["prd"]["min_lint_score"] and not high, g["prd"]["blocking"],
                    f"lint score {lint['score']}; {len(high)} high issue(s)" + (": " + "; ".join(i["message"] for i in high) if high else ""),
                    "; ".join(i["fix"] for i in high), "product manager"))

    ev = run_skill("eval-case-writer", "score_outputs.py", [str(data / "eval_cases.jsonl"), str(data / "eval_outputs.jsonl"),
                                                            "--pass-bar", str(g["answer_quality"]["min_pass_rate"])])
    weak_reqs = sorted(r for r, v in ev["by_requirement"].items() if v < g["answer_quality"]["min_pass_rate"])
    q_ok = ev["pass_rate"] >= g["answer_quality"]["min_pass_rate"] and len(ev["critical_failures"]) <= g["answer_quality"]["critical_failures_allowed"]
    out.append(gate("answer_quality", q_ok, g["answer_quality"]["blocking"],
                    f"pass rate {ev['pass_rate']:.0%} (bar {g['answer_quality']['min_pass_rate']:.0%}); critical failures: "
                    f"{', '.join(ev['critical_failures']) or 'none'}; requirements below bar: {', '.join(weak_reqs) or 'none'}",
                    "fix the failing critical cases and re-run the full eval", "engineering lead"))

    k = g["retrieval"]["k"]
    rr = run_skill("rag-retrieval-eval", "retrieval_eval.py", [str(data / "qrels.csv"), str(data / "retrieval_run.csv"),
                                                               "--queries", str(data / "queries.csv"), "--k", str(k)], ok=(0,))
    run = next(iter(rr["runs"].values()))
    hit = run["overall"][f"hit@{k}"]
    per_type = {c: None for c in run["by_category"]}
    missed_by_type = {}
    for m in run["misses_at_k"]:
        missed_by_type[m["category"]] = missed_by_type.get(m["category"], 0) + 1
    for c, v in run["by_category"].items():
        per_type[c] = round(1 - missed_by_type.get(c, 0) / v["queries"], 3)
    low = {c: h for c, h in per_type.items() if h < g["retrieval"]["min_hit_rate_per_query_type"]}
    out.append(gate("retrieval", hit >= g["retrieval"]["min_hit_rate"] and not low, g["retrieval"]["blocking"],
                    f"hit@{k} {hit:.0%} overall; by question type " + ", ".join(f"{c} {h:.0%}" for c, h in per_type.items()),
                    "fix retrieval for " + ", ".join(low) + " questions (if they turn on exact amounts or codes, a keyword path in hybrid search usually helps)" if low else "raise overall hit rate",
                    "search / ML engineer"))

    cg = g["cost"]
    cost = run_skill("llm-cost-latency", "llm_costs.py", [str(data / "llm_requests.csv"), "--prices", str(data / "prices.json"),
                                                         "--monthly-scale", str(cg["launch_scale"])], ok=(0,))
    monthly = cost["monthly_cost_total"]
    out.append(gate("cost", monthly <= cg["max_monthly_cost"], cg["blocking"],
                    f"{cost['currency']} {monthly:,.0f} a month at {cg['launch_scale']}x pilot traffic "
                    f"(budget {cg['currency']} {cg['max_monthly_cost']:,}); prices are placeholders until replaced",
                    "test the cost scenarios in llm-cost-latency (caching, smaller model) against the eval set", "finance + engineering"))

    lg = g["latency_reliability"]
    f = cost["features"][crit["feature"]]
    out.append(gate("latency_reliability", f["latency_p95_ms"] <= lg["max_p95_ms"] and f["success_rate"] >= lg["min_success_rate"],
                    lg["blocking"], f"{crit['feature']}: p95 {f['latency_p95_ms']:,} ms (max {lg['max_p95_ms']:,}), "
                    f"success {f['success_rate']:.1%} (min {lg['min_success_rate']:.0%})",
                    "reduce prompt size or stream the answer; investigate failed calls", "engineering lead"))

    blockers = [x for x in out if x["status"] == "fail" and x["blocking"]]
    conditions = [x for x in out if x["status"] == "fail" and not x["blocking"]]
    verdict = "no_go" if blockers else ("go_with_conditions" if conditions else "go")
    return {"verdict": verdict, "blockers": [b["gate"] for b in blockers], "conditions": [c["gate"] for c in conditions],
            "gates": out}


def to_md(res):
    words = {"no_go": "NO GO", "go_with_conditions": "GO WITH CONDITIONS", "go": "GO"}
    L = [f"# Launch readiness: {words[res['verdict']]}", ""]
    if res["blockers"]:
        L += [f"Blocked by: {', '.join(res['blockers'])}." + (f" Conditions: {', '.join(res['conditions'])}." if res["conditions"] else ""), ""]
    L += ["| Gate | Status | Evidence | Fix | Owner |", "|---|---|---|---|---|"]
    for gt in res["gates"]:
        st = gt["status"].upper() + ("" if gt["status"] == "pass" else (" (blocking)" if gt["blocking"] else " (condition)"))
        L.append(f"| {gt['gate']} | {st} | {gt['evidence']} | {gt['fix'] or '-'} | {gt['owner'] or '-'} |")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = readiness(Path(a.data))
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_md(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
