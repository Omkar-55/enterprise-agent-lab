"""Combine rule checks and judge scores into a weighted scorecard per call."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from .rules import RULES

ROOT = Path(__file__).resolve().parents[1]


def load_rubric(path: Path | None = None) -> dict:
    rubric = yaml.safe_load((path or ROOT / "rubric.yaml").read_text())
    total = sum(it["weight"] for it in rubric["items"])
    if total != 100:
        raise ValueError(f"Rubric weights add up to {total}, not 100")
    for it in rubric["items"]:
        if it["type"] == "rule" and it["id"] not in RULES:
            raise ValueError(f"No rule implementation for {it['id']}")
    return rubric


def load_transcript(path: Path) -> dict:
    t = json.loads(Path(path).read_text())
    if not t.get("turns") or any(x.get("speaker") not in {"agent", "customer"} for x in t["turns"]):
        raise ValueError(f"{path}: turns must have speaker 'agent' or 'customer'")
    t.setdefault("call_id", Path(path).stem)
    return t


def score_call(t: dict, rubric: dict, judge) -> dict:
    items = rubric["items"]
    judged = judge.score(t, [it for it in items if it["type"] == "judge"])
    rows, total, critical_fail = [], 0.0, False
    for it in items:
        if it["type"] == "rule":
            ok, evidence, turn = RULES[it["id"]](t)
            points = it["weight"] if ok else 0
            row = {"id": it["id"], "type": "rule", "passed": ok, "score": 2 if ok else 0, "evidence": evidence, "turn": turn}
        else:
            j = judged[it["id"]]
            points = it["weight"] * j["score"] / 2
            row = {"id": it["id"], "type": "judge", "passed": j["score"] == 2, **j}
        row.update(weight=it["weight"], points=round(points, 1), critical=it["critical"])
        if not row["passed"]:
            row["tip"] = it["tip"]
            if it["critical"]:
                critical_fail = True
        total += points
        rows.append(row)
    final = 0.0 if critical_fail else round(total, 1)
    return {
        "call_id": t["call_id"], "channel": t.get("channel", "unknown"), "score": final, "raw_score": round(total, 1),
        "critical_fail": critical_fail, "passed": final >= rubric["pass_mark"], "judge": judge.name,
        "items": rows, "coaching": [r["tip"] for r in rows if not r["passed"]],
        "flags": [r["id"] for r in rows if r.get("critical") and not r["passed"]]
                 + [f"unverified_evidence:{r['id']}" for r in rows if r.get("evidence_verified") is False],
    }


def summarise(results: list[dict], rubric: dict) -> dict:
    n = len(results) or 1
    per_item = {}
    for it in rubric["items"]:
        rows = [next(r for r in res["items"] if r["id"] == it["id"]) for res in results]
        per_item[it["id"]] = round(sum(r["passed"] for r in rows) / n, 2)
    return {
        "calls": len(results),
        "pass_rate": round(sum(r["passed"] for r in results) / n, 2),
        "avg_score": round(sum(r["score"] for r in results) / n, 1),
        "critical_fail_rate": round(sum(r["critical_fail"] for r in results) / n, 2),
        "item_pass_rates": per_item,
        "weakest_items": [k for k in sorted(per_item, key=per_item.get) if per_item[k] < 1][:3],
    }
