"""Run every image and video eval in model mode and add up what was sent.

    python tools/run_model_evals.py               # real model: key from each demo's .env or the environment
    python tools/run_model_evals.py --standin     # a local stand-in model, no key, no spend (checks the plumbing
                                                  # and counts the images the real run would send)
    python tools/run_model_evals.py -k solar      # demos whose folder name contains "solar"

EVAL_SAMPLE=N changes each eval's sample size; --all sends every case (a much bigger run). The whole repo's
live run (tools/live_run/live_run.py at the repo root) runs the same evals with its own cap and resume.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

THEME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(THEME / "tools"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--standin", action="store_true", help="use a local stand-in model instead of DeepSeek")
    ap.add_argument("-k", default="", help="only demos whose folder name contains this")
    ap.add_argument("--all", action="store_true", help="send every case, not the default sample")
    args = ap.parse_args()
    demos = sorted(p.parents[1].name for p in THEME.glob("*/evals/run_evals.py")
                   if "--model" in p.read_text() and args.k in p.parents[1].name)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    srv = None
    if args.standin:
        import standin_vision as sv
        srv, _state, url = sv.serve()
        env.update(LLM_PROVIDER="custom", LLM_BASE_URL=url, LLM_API_KEY="standin", LLM_MAX_RETRIES="0")
    tot = dict(calls=0, images=0, failed=0, cost=0.0)
    passed = cases = 0
    t0 = time.time()
    print(f"{'demo':<32} {'score':<28} calls images failed")
    for d in demos:
        p = subprocess.run([sys.executable, "evals/run_evals.py", "--model"] + (["--all"] if args.all else []),
                           cwd=THEME / d, env=env, capture_output=True, text=True, timeout=3600)
        out = p.stdout + p.stderr
        scores = re.findall(r"(\d+)/(\d+) scenarios pass", out)
        a, b = sum(int(x) for x, _ in scores), sum(int(y) for _, y in scores)
        passed, cases = passed + a, cases + b
        m = re.search(r"model calls (\d+) · images sent (\d+) · failed answers (\d+) · est\. \$([\d.]+)", out)
        if m:
            for k, v in zip(("calls", "images", "failed"), m.groups()[:3]):
                tot[k] += int(v)
            tot["cost"] += float(m.group(4))
        cells = m.groups()[:3] if m else ("?", "?", "?")
        print(f"{d:<32} {f'{a}/{b} scenarios pass':<28} {cells[0]:>5} {cells[1]:>6} {cells[2]:>6}"
              + ("" if p.returncode == 0 and m else "   (did not finish: run it on its own to see why)"))
    if srv:
        srv.shutdown()
    print(f"\nall: {passed}/{cases} scenarios pass · model calls {tot['calls']} · images sent {tot['images']} · "
          f"failed answers {tot['failed']} · est. ${tot['cost']:.4f} · {time.time() - t0:.0f}s"
          + (" (stand-in model: the scores mean nothing, the counts are what a real run sends)" if args.standin else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
