"""Every image and video eval's model mode, run against a local stand-in model: a well-formed answer, a reply
that isn't JSON, JSON of the wrong shape, a server error, and a timeout. Each run must finish, print its
scenarios-pass line and its call count, exit 0, and count unusable answers instead of crashing.

    python -m pytest -q tools/test_model_mode.py            # all demos
    python -m pytest -q tools/test_model_mode.py -k solar   # one demo
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

THEME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(THEME / "tools"))
import standin_vision as sv  # noqa: E402

DEMOS = sorted(p.parents[1].name for p in THEME.glob("*/evals/run_evals.py") if "--model" in p.read_text())


@pytest.fixture(scope="module")
def standin():
    srv, state, url = sv.serve()
    yield state, url
    srv.shutdown()


def run(demo, url, timeout="20"):
    env = dict(os.environ, LLM_PROVIDER="custom", LLM_BASE_URL=url, LLM_API_KEY="standin", EVAL_SAMPLE="1",
               LLM_TIMEOUT=timeout, LLM_MAX_RETRIES="0", PYTHONUNBUFFERED="1")
    env.pop("DEEPSEEK_API_KEY", None)
    env.pop("OPENROUTER_API_KEY", None)
    p = subprocess.run([sys.executable, "evals/run_evals.py", "--model"], cwd=THEME / demo, env=env,
                       capture_output=True, text=True, timeout=900)
    return p.returncode, p.stdout + p.stderr


@pytest.mark.parametrize("demo", DEMOS)
@pytest.mark.parametrize("mode", ["schema", "garbage", "wrong", "500", "slow:3"])
def test_model_mode_survives(standin, demo, mode):
    state, url = standin
    state.mode = mode
    before = state.calls
    code, out = run(demo, url, timeout="1" if mode.startswith("slow") else "20")
    assert code == 0, out[-1500:]
    assert re.search(r"\d+/\d+ scenarios pass", out), out[-1500:]
    m = re.search(r"model calls (\d+) · images sent (\d+) · failed answers (\d+)", out)
    assert m, out[-1500:]
    calls, images, failed = map(int, m.groups())
    assert state.calls >= before + (1 if calls else 0)
    if mode in ("garbage", "500", "slow:3") and calls:
        assert failed >= 1, out[-1500:]   # unusable answers are counted, not hidden
    # "wrong" (JSON of another shape) may parse where every field is optional; the demo must still finish
    assert (THEME / demo / "evals" / "results_model.md").exists()
