"""The bad-model check (evals/bad_model.py) in the test suite: every check holds, except the known gaps it lists."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_bad_model_checks():
    p = subprocess.run([sys.executable, "evals/bad_model.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-2000:]
