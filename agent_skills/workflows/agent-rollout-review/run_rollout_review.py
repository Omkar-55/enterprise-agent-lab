#!/usr/bin/env python3
"""Agent rollout review: should an AI agent that has run in pilot go to every customer?

Three skills, chained the way an AI product manager would use them:

  1. agent-autonomy-policy  sets a level for each of the agent's actions from the cost of a mistake and its tested
                            error rate (the plan before the pilot looked at real conversations)
  2. ai-incident-review     reads the pilot's transcripts for false claims, made-up amounts, hidden failures and leaks
  3. ai-build-buy-wait      decides whether to keep building the agent, move to a vendor or wait, with the build's
                            quality replaced by what the pilot measured

The joining logic: each finding is tied to the actions in its conversation (the tools called, or for a claim with no
tool call, the action its words name). An action tied to a finding that was going to run alone is held at approve
until the fix lands; an action already at approve keeps its level and gets the fix as a condition. The pilot's share of
conversations with no finding becomes the build option's quality. Any high finding means the rollout waits for its fix.

Usage:
  run_rollout_review.py [--data DIR] [--format json|md]
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parent.parent / "skills"
CLAIM_WORDS = {"refund": ("refund",), "credit": ("credit", "wallet", "goodwill"), "cancel": ("cancel",),
               "booking": ("book", "pickup", "reschedul", "slot"), "update": ("update", "address", "change"),
               "send": ("send", "label", "email"), "escalate": ("escalat", "human", "handoff")}


def run_skill(skill, script, args, ok=(0, 1)):
    p = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *args],
                       capture_output=True, text=True)
    if p.returncode not in ok or not p.stdout.strip():
        raise RuntimeError(f"{skill}/{script} failed: {p.stderr.strip()[:300]}")
    return json.loads(p.stdout)


def tools_by_conversation(path):
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("role") == "tool" and r.get("tool"):
                out.setdefault(str(r["conversation_id"]), set()).add(r["tool"])
    return out


def actions_for(finding, tools, names):
    hit = set(tools.get(finding["conversation_id"], set())) & set(names)
    if finding["code"] == "UNBACKED_CLAIM":
        kind = finding["detail"].split(" done")[0].replace("says ", "").strip()
        words = CLAIM_WORDS.get(kind, (kind,))
        hit |= {n for n in names if any(w in n for w in words)}
    return sorted(hit)


def review(data):
    autonomy = run_skill("agent-autonomy-policy", "autonomy.py", [str(data / "actions.csv")])
    incidents = run_skill("ai-incident-review", "incident_review.py", [str(data / "pilot_transcripts.jsonl")])
    names = [a["action"] for a in autonomy["actions"]]
    tools = tools_by_conversation(data / "pilot_transcripts.jsonl")
    cat = {c["cause"]: c["fix"] for c in incidents["causes"]}
    code_cause = {}
    catalogue = json.loads((SKILLS / "ai-incident-review" / "assets" / "incident_catalogue.json").read_text())["codes"]
    for code, v in catalogue.items():
        code_cause[code] = v["cause"]

    plan = {a["action"]: {"action": a["action"], "planned_level": a["level"], "level": a["level"],
                          "findings": [], "conditions": []} for a in autonomy["actions"]}
    linked = {}
    for f in incidents["findings"]:
        if f["code"] != "UNGROUNDED_AMOUNT":
            linked.setdefault(f["conversation_id"], set()).update(actions_for(f, tools, names))
    for f in incidents["findings"]:
        acts = actions_for(f, tools, names)
        if f["code"] == "UNGROUNDED_AMOUNT" and not acts:  # an amount with no tool: tie it to what the same reply claimed
            acts = sorted(linked.get(f["conversation_id"], set()))
        for n in acts:
            p = plan[n]
            p["findings"].append(f"{f['code']} in {f['conversation_id']}")
            fix = cat.get(code_cause[f["code"]], catalogue[f["code"]]["fix"])
            if fix not in p["conditions"]:
                p["conditions"].append(fix)
    for p in plan.values():
        if p["findings"] and p["level"] in ("auto", "auto_log"):
            p["level"] = "approve"
            p["change"] = f"held at approve: {len(p['findings'])} pilot finding(s), until the fix lands and those conversations pass in the eval set"

    s = incidents["summary"]
    measured = round(100 * (s["conversations"] - s["conversations_affected"]) / s["conversations"], 1)
    feature = json.loads((data / "feature.json").read_text(encoding="utf-8"))
    estimated = feature["options"]["build"]["quality_pct"]
    with tempfile.TemporaryDirectory() as d:
        fp = Path(d) / "feature.json"
        fp.write_text(json.dumps(feature), encoding="utf-8")
        on_estimate = run_skill("ai-build-buy-wait", "build_buy_wait.py", [str(fp)], ok=(0,))
        feature["options"]["build"]["quality_pct"] = measured
        fp.write_text(json.dumps(feature), encoding="utf-8")
        bbw = run_skill("ai-build-buy-wait", "build_buy_wait.py", [str(fp)], ok=(0,))

    high = s["high"]
    if high:
        verdict = "hold"
        why = f"{high} high finding(s) in the pilot; widen once their fixes land and those conversations pass"
    elif any(p.get("change") for p in plan.values()):
        verdict = "widen_with_limits"
        why = "no high findings; some actions held at approve"
    else:
        verdict = "widen"
        why = "no findings tied to the agent's actions"
    return {"verdict": verdict, "why": why,
            "pilot": {"conversations": s["conversations"], "affected": s["conversations_affected"], "high": high,
                      "money_at_risk_inr": s["money_at_risk_inr"], "causes": [c["cause"] for c in incidents["causes"]]},
            "actions": list(plan.values()),
            "build_quality": {"estimated_pct": estimated, "measured_in_pilot_pct": measured,
                              "note": "measured is the share of pilot conversations with no finding; the vendor's quality is "
                                      "its own figure, so test it on the same conversations before signing"},
            "build_buy_wait": {"option": bbw["recommendation"]["option"],
                               "option_on_estimated_quality": on_estimate["recommendation"]["option"], "why": bbw["recommendation"]["why"],
                               **({"close_call": bbw["recommendation"]["close_call"]} if bbw["recommendation"].get("close_call") else {}),
                               "options": {k: {"net_value_inr": v["net_value_inr"], "gates_failed": v["gates_failed"]}
                                           for k, v in bbw["options"].items()}}}


def to_md(r):
    L = [f"# Agent rollout review: {r['verdict'].upper().replace('_', ' ')}", "", r["why"] + ".", "",
         f"Pilot: {r['pilot']['affected']} of {r['pilot']['conversations']} conversations with a finding, "
         f"{r['pilot']['high']} high, money at risk {r['pilot']['money_at_risk_inr']:,.0f}.", "",
         "| Action | Planned | After the pilot | Pilot findings | Fix before widening |", "|---|---|---|---|---|"]
    for a in r["actions"]:
        L.append(f"| {a['action']} | {a['planned_level']} | {a['level']} | {', '.join(a['findings']) or '-'} | "
                 f"{'; '.join(a['conditions']) or '-'} |")
    b, q = r["build_buy_wait"], r["build_quality"]
    L += ["", f"**Build, buy or wait: {b['option']}.** The build was estimated at {q['estimated_pct']:g}% quality; "
          f"the pilot measured {q['measured_in_pilot_pct']:g}%. On the estimate the answer would have been "
          f"{b['option_on_estimated_quality']}. " + "; ".join(b["why"]) + "."]
    L.append(q["note"][0].upper() + q["note"][1:] + ".")
    if b.get("close_call"):
        L.append(f"Close call: {b['close_call']}.")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    r = review(Path(a.data))
    print(json.dumps(r, indent=2, ensure_ascii=False) if a.format == "json" else to_md(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
