"""Per-frame vision backends: DeepSeek Flash (default) / OpenRouter via one OpenAI-compatible client, and a mock."""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .schemas import FrameReading, reading_json_schema

SYSTEM_PROMPT = """You look at one frame from an overhead warehouse safety camera. You report where people and
forklifts are and what protective equipment each person is wearing. You do not identify anyone and you
do not judge whether a rule was broken.

Rules:
- people: every person visible, with a whole-body box as [ymin, xmin, ymax, xmax] on a 0-1000 grid.
- vest: true only if a hi-vis vest or jacket is visible on the torso. hard_hat: true only if a hard hat or
  safety helmet is visible on the head.
- forklift: its box on the same grid, or null if there is none in the frame.
- Never describe faces, clothing beyond the two items above, or anything that could identify a person.
- usable false if the frame is too dark or blurred to see people.
"""


@dataclass
class VisionCall:
    reading: FrameReading
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None


class Vision(Protocol):
    name: str
    model: str

    def read_frame(self, clip: str, t: float, png: Path) -> VisionCall: ...


class MockVision:
    """Replays saved readings keyed by clip and second."""
    name = "mock"
    model = "mock"

    def __init__(self, fixture: str | Path):
        self.data = json.loads(Path(fixture).read_text())

    def read_frame(self, clip: str, t: float, png: Path) -> VisionCall:
        key = str(int(round(t)))
        if clip not in self.data or key not in self.data[clip]:
            raise KeyError(f"No mock reading for {clip} at {t}s")
        return VisionCall(FrameReading.model_validate(self.data[clip][key]), 900, 120, (900 * 0.30 + 120 * 1.20) / 1e6)


class ChatVision:
    def __init__(self, provider: str = "deepseek", model: str | None = None, api_key: str | None = None):
        from .llm import PROVIDERS, ChatClient

        self.llm = ChatClient(provider, api_key)
        self.name = provider
        self.model = model or os.getenv("PPE_MODEL_" + provider.upper()) or PROVIDERS[provider]["default_model"]

    def read_frame(self, clip: str, t: float, png: Path) -> VisionCall:
        url = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
        content = [{"type": "image_url", "image_url": {"url": url, "detail": "high"}},
                   {"type": "text", "text": f"Camera {clip}, t={t:.1f}s."}]
        r = self.llm.json_call(self.model, SYSTEM_PROMPT, content, reading_json_schema(), "frame_reading",
                               max_tokens=800)
        return VisionCall(FrameReading.model_validate_json(r.text), r.input_tokens, r.output_tokens, r.cost_usd)


def default_live_vision(provider: str | None = None, model: str | None = None) -> Vision:
    from .llm import pick_provider

    provider = pick_provider(provider)
    if provider in ("deepseek", "openrouter"):
        return ChatVision(provider, model)
    raise RuntimeError("No API key found. Set DEEPSEEK_API_KEY (or OPENROUTER_API_KEY) in .env, or run with --mock.")
