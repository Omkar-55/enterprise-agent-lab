"""Every generative UI demo that calls a model, against fake models that misbehave. A finding fails the test."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import sweep  # noqa: E402


def test_the_sweep_covers_every_demo_that_calls_a_model():
    names = sweep.demos()
    assert len(names) >= 24 and "workspace_composer_agent" in names and "loan_offer_agent" in names


def test_no_demo_lets_a_misbehaving_model_through():
    res = sweep.sweep(sweep.demos())
    bad = {d: {m: v["findings"] for m, v in r.items() if v["findings"]} for d, r in res.items()}
    bad = {d: m for d, m in bad.items() if m}
    assert not bad, bad
    assert set(res["workspace_composer_agent"]) == set(sweep.MODES)  # the composer also gets the forbidden button
