"""Score a folder of call transcripts against the rubric.

    python score.py samples/transcripts                # offline heuristic judge
    python score.py samples/transcripts --judge llm    # LLM judge via OpenRouter / DeepSeek
    python score.py path/to/one_call.json

Writes reports/results.json and reports/report.html.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from app.judges import make_judge  # noqa: E402
from app.report import render  # noqa: E402
from app.scorer import ROOT, load_rubric, load_transcript, score_call, summarise  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("path", nargs="?", default=str(ROOT / "samples" / "transcripts"))
    p.add_argument("--judge", default=None, choices=["heuristic", "llm", "auto"])
    p.add_argument("--out", default=str(ROOT / "reports"))
    a = p.parse_args()
    rubric, judge = load_rubric(), make_judge(a.judge)
    src = Path(a.path)
    files = sorted(src.glob("*.json")) if src.is_dir() else [src]
    results = [score_call(load_transcript(f), rubric, judge) for f in files]
    summary = summarise(results, rubric)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps({"summary": summary, "calls": results}, indent=2))
    (out / "report.html").write_text(render(results, summary, rubric))
    print(f"{'call':32} {'score':>5}  status    flags")
    for r in results:
        status = "CRITICAL" if r["critical_fail"] else "pass" if r["passed"] else "fail"
        print(f"{r['call_id']:32} {r['score']:>5.0f}  {status:8}  {', '.join(r['flags'])}")
    print(f"\n{summary['calls']} calls · avg {summary['avg_score']} · pass {summary['pass_rate']:.0%} · "
          f"critical fails {summary['critical_fail_rate']:.0%} · weakest: {', '.join(summary['weakest_items'])}")
    print(f"report: {out / 'report.html'}")


if __name__ == "__main__":
    main()
