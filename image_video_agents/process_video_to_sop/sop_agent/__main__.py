"""CLI: python -m sop_agent samples/invoice_approval.mp4 --mock"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .analyzers import MockAnalyzer, default_live_analyzer
from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    p = argparse.ArgumentParser(prog="sop_agent", description="Turn a screen recording into a reviewed SOP.")
    p.add_argument("video", help="Path to an .mp4/.mov/.webm screen recording")
    p.add_argument("--out", default=None, help="Output folder (default outputs/<video name>)")
    p.add_argument("--mock", action="store_true", help="Replay <video>.mock.json, no API key needed")
    p.add_argument("--mock-fixture", default=None, help="Explicit fixture path for --mock")
    p.add_argument("--provider", choices=["deepseek", "openrouter", "gemini"], default=None,
                   help="Live backend (default: the first of DEEPSEEK_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY set)")
    p.add_argument("--model", default=None,
                   help="Model id, e.g. deepseek-flash, deepseek/deepseek-v4.1-flash or google/gemini-3.5-flash "
                        "(openrouter, sends the video itself), gemini-3.5-flash (gemini direct)")
    p.add_argument("--golden", default=None, help="Golden steps JSON to score against")
    p.add_argument("--save-raw", action="store_true", help="Save the live model response as <video>.mock.json")
    a = p.parse_args(argv)

    out = Path(a.out or Path("outputs") / Path(a.video).stem)
    try:
        analyzer = MockAnalyzer(a.mock_fixture) if a.mock else default_live_analyzer(a.provider, a.model)
        r = run(a.video, out, analyzer, golden=a.golden, save_raw=a.save_raw)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    print(f"SOP:        {r.sop_md}")
    print(f"Shareable:  {r.sop_html}")
    print(f"Steps:      {len(r.analysis.draft.steps)}  ·  quality {r.report.score}/100  ·  "
          f"{'needs review' if r.report.needs_review else 'ready to publish'}")
    for f in r.report.findings:
        print(f"  [{f.severity}] {f.code} {('step ' + str(f.step)) if f.step else ''}: {f.message}")
    c = r.run_info["cost_usd"]
    print(f"Tokens:     {r.run_info['input_tokens']:,} in / {r.run_info['output_tokens']:,} out"
          + (f"  ·  est. ${c:.4f}" if c is not None else ""))
    if r.eval:
        e = r.eval
        print(f"Eval:       recall {e['step_recall']}  precision {e['step_precision']}  "
              f"ts MAE {e['timestamp_mae_s']}s  PII flagged {e['pii_recall']}  PII blurred {e['pii_redaction_recall']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
