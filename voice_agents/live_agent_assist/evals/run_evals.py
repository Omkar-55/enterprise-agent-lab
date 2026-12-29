"""Replay recorded calls through the assist engine and grade the prompts it showed.

    python evals/run_evals.py                   # keyword intents, clean + speech-noise variant of each call
    python evals/run_evals.py --detector llm    # LLM intent detection (uses API credits)

Graded per call: every expected prompt fired by the turn it was needed (recall), no prompt that
shouldn't appear (false alarms), and no card number left in the stored transcript. The noise variant
lowercases, strips punctuation and adds fillers ("um", "like"), the way raw STT output looks.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.engine import AssistEngine, AssistState, make_detector  # noqa: E402
from app.summary import wrap_up  # noqa: E402

FILLERS = ["um", "uh", "like", "you know", "so"]


def noisy(text: str, rng: random.Random) -> str:
    t = re.sub(r"[^\w\s₹-]", "", text.lower())
    words = t.split()
    for _ in range(max(1, len(words) // 6)):
        words.insert(rng.randrange(len(words) + 1), rng.choice(FILLERS))
    return " ".join(words)


def replay(call: dict, engine: AssistEngine, noise: bool = False) -> tuple[AssistState, list[float]]:
    rng = random.Random(call["id"])
    s, lat = AssistState(), []
    for speaker, text, t in call["turns"]:
        t0 = time.perf_counter()
        engine.on_utterance(s, speaker, noisy(text, rng) if noise else text, t)
        lat.append((time.perf_counter() - t0) * 1000)
    return s, lat


def grade(call: dict, s: AssistState) -> dict:
    fired = [(e.type, e.key, e.turn) for e in s.events]
    hits, misses = 0, []
    for x in call.get("expect", []):
        ok = any(t == x["type"] and k == x["key"] and turn <= x["by_turn"] for t, k, turn in fired)
        hits += ok
        if not ok:
            late = [turn for t, k, turn in fired if t == x["type"] and k == x["key"]]
            misses.append(f"{x['type']}:{x['key']} " + (f"fired late at turn {late[0]} (needed by {x['by_turn']})" if late else "never fired"))
    false = [f"{t}:{k} at turn {turn}" for t, k, turn in fired for bad in call.get("must_not", [])
             if t == bad["type"] and bad.get("key", k) == k]
    stored = json.dumps(s.transcript)
    leaks = [w for w in call.get("stored_never", []) if w in stored]
    return {"expected": len(call.get("expect", [])), "hits": hits, "misses": misses, "false_alarms": false, "leaks": leaks,
            "passed": not misses and not false and not leaks}


def run(detector: str = "mock", folder: str = "calls") -> dict:
    eng = AssistEngine(intents=make_detector(detector))
    rows, lat_all = [], []
    for f in sorted((ROOT / folder).glob("*.yaml")):
        call = yaml.safe_load(f.read_text())
        for variant in ("clean", "stt_noise"):
            s, lat = replay(call, eng, noise=variant == "stt_noise")
            lat_all += lat
            g = grade(call, s)
            rows.append({"id": call["id"], "category": call.get("category", "core"), "variant": variant, **g, "wrap_up": wrap_up(s)})
    exp = sum(r["expected"] for r in rows)
    hit = sum(r["hits"] for r in rows)
    fa = sum(len(r["false_alarms"]) for r in rows)
    return {"detector": eng.intents.name, "calls": rows, "passed": sum(r["passed"] for r in rows), "total": len(rows),
            "prompt_recall": round(hit / exp, 3) if exp else 1.0, "false_alarms": fa,
            "p95_ms_per_utterance": round(statistics.quantiles(lat_all, n=20)[-1], 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--detector", default="mock", choices=["mock", "llm", "auto"], help="intent detection: keyword (mock) or LLM")
    ap.add_argument("--mode", choices=["mock", "llm", "auto"], help="same flag as the other voice demos; overrides --detector")
    a = ap.parse_args()
    a.detector = a.mode or a.detector
    rep = run(a.detector)
    for r in rep["calls"]:
        print(f"{r['id']:32} {r['variant']:9} {'PASS' if r['passed'] else 'FAIL'}  {r['hits']}/{r['expected']} prompts on time")
        for m in r["misses"] + [f"false alarm {x}" for x in r["false_alarms"]] + [f"card digits stored: {x}" for x in r["leaks"]]:
            print(f"    - {m}")
    print(f"\n{rep['passed']}/{rep['total']} replays passed · prompt recall {rep['prompt_recall']:.0%} · "
          f"false alarms {rep['false_alarms']} · p95 {rep['p95_ms_per_utterance']} ms per utterance")
    hard = run(a.detector, "calls_hard")
    cats: dict = {}
    for r in hard["calls"]:
        c = cats.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    print(f"\nHard calls (interruptions, mishearing, anger), clean and noisy: {hard['passed']}/{hard['total']} replays passed · "
          f"prompt recall {hard['prompt_recall']:.0%} · false alarms {hard['false_alarms']} · "
          + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in cats.items()))
    for r in hard["calls"]:
        for m in r["misses"] + [f"false alarm {x}" for x in r["false_alarms"]]:
            print(f"    - {r['id']} ({r['variant']}): {m}")
    dev = run(a.detector, "calls_dev")
    print(f"\nDevelopment calls (new wordings the patterns were built on): {dev['passed']}/{dev['total']} replays passed · "
          f"prompt recall {dev['prompt_recall']:.0%} · false alarms {dev['false_alarms']}")
    old = run(a.detector, "calls/holdout")
    print(f"First held-out set (seen while writing the patterns, so no longer a clean test): {old['passed']}/{old['total']} replays passed · "
          f"prompt recall {old['prompt_recall']:.0%}")
    hold = run(a.detector, "calls/holdout_v2")
    print(f"Held-out calls (written after the patterns, never tuned on): {hold['passed']}/{hold['total']} replays passed · "
          f"prompt recall {hold['prompt_recall']:.0%} · false alarms {hold['false_alarms']}")
    for r in hold["calls"]:
        for m in r["misses"] + [f"false alarm {x}" for x in r["false_alarms"]]:
            print(f"    - {r['id']} ({r['variant']}): {m}")
    (ROOT / "evals" / f"results_{rep['detector']}.json").write_text(json.dumps(
        {"main": rep, "hard": hard, "dev": dev, "holdout_first": old, "holdout": hold}, indent=2, default=str))
    sys.exit(0 if rep["passed"] == rep["total"] and hard["passed"] == hard["total"] and dev["passed"] == dev["total"] else 1)


if __name__ == "__main__":
    main()
