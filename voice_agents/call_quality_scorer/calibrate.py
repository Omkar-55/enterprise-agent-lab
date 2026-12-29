"""How well does the judge agree with a human QA analyst?

    python calibrate.py                 # heuristic judge vs samples/human_labels.yaml
    python calibrate.py --judge llm     # LLM judge vs the same labels

Reports exact agreement, within-one agreement and quadratic weighted kappa per item.
A judge you haven't calibrated is a judge you shouldn't automate decisions with.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

from app.judges import make_judge  # noqa: E402
from app.scorer import ROOT, load_rubric, load_transcript  # noqa: E402


def weighted_kappa(a: list[int], b: list[int], k: int = 3) -> float:
    """Quadratic weighted Cohen's kappa for scores 0..k-1."""
    n = len(a)
    if n == 0:
        return 0.0
    obs = [[0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[x][y] += 1
    ha, hb = [sum(r) for r in obs], [sum(obs[i][j] for i in range(k)) for j in range(k)]
    w = [[(i - j) ** 2 / (k - 1) ** 2 for j in range(k)] for i in range(k)]
    num = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    den = sum(w[i][j] * ha[i] * hb[j] / n for i in range(k) for j in range(k))
    return 1.0 if den == 0 else round(1 - num / den, 2)


def calibrate(judge, labels_path: Path | None = None) -> dict:
    rubric = load_rubric()
    items = [it for it in rubric["items"] if it["type"] == "judge"]
    labels = yaml.safe_load((labels_path or ROOT / "samples" / "human_labels.yaml").read_text())
    pairs = {it["id"]: ([], []) for it in items}
    for call_id, human in labels.items():
        t = load_transcript(ROOT / "samples" / "transcripts" / f"{call_id}.json")
        got = judge.score(t, items)
        for it in items:
            pairs[it["id"]][0].append(human[it["id"]])
            pairs[it["id"]][1].append(got[it["id"]]["score"])
    report = {}
    for iid, (h, j) in pairs.items():
        n = len(h)
        report[iid] = {"n": n, "exact": round(sum(x == y for x, y in zip(h, j)) / n, 2),
                       "within_one": round(sum(abs(x - y) <= 1 for x, y in zip(h, j)) / n, 2),
                       "kappa": weighted_kappa(h, j)}
    return report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--judge", default=None, choices=["heuristic", "llm", "auto"])
    a = p.parse_args()
    judge = make_judge(a.judge)
    rep = calibrate(judge)
    print(f"judge: {judge.name}\n{'item':22} {'exact':>6} {'±1':>6} {'kappa':>6}")
    for iid, r in rep.items():
        print(f"{iid:22} {r['exact']:>6.0%} {r['within_one']:>6.0%} {r['kappa']:>6}")


if __name__ == "__main__":
    main()
