"""Model mode for this demo's scenario eval (shared by every image and video demo; keep the copies identical).

    python evals/run_evals.py --model            # a small sample, sent to DeepSeek Flash (or LLM_PROVIDER)
    python evals/run_evals.py --model --all      # every case
    EVAL_SAMPLE=5 python evals/run_evals.py --model

The same cases and the same scoring as the default run; only the model's readings come from a real model
instead of being simulated from what was drawn. A model answer that is malformed, refused or too slow fails
that case (it is counted, and the run goes on). Settings come from the environment, as the repo's live-run
tool sets them: LLM_PROVIDER (deepseek, openrouter or custom), LLM_MODEL, LLM_BASE_URL, LLM_TIMEOUT, and the
key (DEEPSEEK_API_KEY, OPENROUTER_API_KEY or LLM_API_KEY).
"""
from __future__ import annotations

import os
import sys
import time

MODEL = "--model" in sys.argv
ALL = "--all" in sys.argv


def load_env(root) -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(root / ".env")
    except ImportError:
        pass


def sample(cases: dict, default: int) -> dict:
    """The first N cases of a set in model mode (all of them with --all); every case otherwise."""
    if not MODEL or ALL:
        return cases
    n = int(os.getenv("EVAL_SAMPLE", default))
    return dict(list(cases.items())[:n])


def provider() -> str:
    p = os.getenv("LLM_PROVIDER")
    if p:
        return p
    if os.getenv("DEEPSEEK_API_KEY"):
        return "deepseek"
    if os.getenv("OPENROUTER_API_KEY"):
        return "openrouter"
    raise SystemExit("Model mode needs a key: set DEEPSEEK_API_KEY (or OPENROUTER_API_KEY) in this demo's .env, "
                     "or run it through tools/live_run.")


def model_name():
    return os.getenv("LLM_MODEL") or None


class ModelFailed(Exception):
    """The model's answer could not be used: malformed, refused, or it timed out."""


class Meter:
    """Wraps the demo's live vision object: counts calls, images and cost, and turns any failure into
    ModelFailed so the case fails and the run carries on. `images` maps a method name to the images it sends."""

    def __init__(self, inner, images: dict[str, int] | None = None):
        self._inner, self._images = inner, images or {}
        self.calls = self.images = self.failed = 0
        self.cost = 0.0
        self.seconds = 0.0
        self.errors: list[str] = []

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def wrapped(*a, **kw):
            n = self._images.get(name, 1)
            if callable(n):
                n = n(*a, **kw)
            self.calls += 1
            self.images += n
            t0 = time.time()
            try:
                out = attr(*a, **kw)
            except Exception as e:  # malformed JSON, schema mismatch, HTTP error, timeout
                self.failed += 1
                msg = f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}"
                self.errors.append(msg)
                raise ModelFailed(msg) from e
            finally:
                self.seconds += time.time() - t0
            self.cost += float(getattr(out, "cost_usd", 0) or 0)
            sent = getattr(out, "frames_sent", None)  # a video reader that reports what it actually sent
            if isinstance(sent, int):
                self.images += sent - n
            return out
        return wrapped


def line(meter: Meter) -> str:
    return (f"model calls {meter.calls} · images sent {meter.images} · failed answers {meter.failed} · "
            f"est. ${meter.cost:.4f} · {meter.seconds:.0f}s waiting")


class Mixed:
    """For batch evals whose checks compare items with each other (reused photos, a whole shift): the real model
    reads only the sampled items, the simulated readings cover the rest, and scoring looks at the sampled ones.
    `pick(*args)` returns the item a call belongs to if it is sampled, else None. A failed answer marks that
    item failed (see `failed_keys`) and the simulated reading stands in so the batch can finish."""

    def __init__(self, meter: Meter, fallback, pick):
        self.meter, self.fallback, self.pick = meter, fallback, pick
        self.failed_keys: set = set()

    def __getattr__(self, name):
        def call(*a, **kw):
            key = self.pick(*a, **kw)
            if key is None:
                return getattr(self.fallback, name)(*a, **kw)
            try:
                return getattr(self.meter, name)(*a, **kw)
            except ModelFailed:
                self.failed_keys.add(key)
                return getattr(self.fallback, name)(*a, **kw)
        return call


def spread(keys: list, default: int) -> list:
    """N keys spread evenly over the list (so a sample covers each group of scenarios); all with --all."""
    if not MODEL or ALL:
        return list(keys)
    n = min(len(keys), int(os.getenv("EVAL_SAMPLE", default)))
    if n <= 0:
        return []
    step = len(keys) / n
    return [keys[int(i * step)] for i in range(n)]
