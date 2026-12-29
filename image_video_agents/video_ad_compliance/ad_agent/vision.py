"""Read every key frame of the ad: on-screen text with boxes and line height, and the brand logo.

DeepSeek Flash takes images, not video, so ffmpeg picks key frames and they go in one call,
each labelled with its timestamp.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .schemas import AdReading, FrameReading, OnScreenText, reading_json_schema
from .video import VideoMeta, sample_keyframes

SYSTEM_PROMPT = """You are an advertising compliance reviewer. You read key frames from a video ad and
transcribe every piece of on-screen text exactly as written, so rules can be checked in code.

For each frame:
- `t_s`: the timestamp given before the frame.
- `texts`: every text block, transcribed exactly (keep symbols like * ^ # % and currency).
  kind: headline (main message), claim (a promise about the product, returns, price, safety),
  footnote (small text that qualifies a claim, often starts with *), disclaimer (regulatory warning), other.
  box: [ymin, xmin, ymax, xmax] on a 0-1000 grid. line_height: height of ONE line of that text on the same grid.
- `logo_visible`: is the advertiser's logo on screen; logo_box if so.
Do not paraphrase, correct or skip small print: small print is what this review is for.
"""


@dataclass
class VisionCall:
    reading: AdReading
    model: str
    frames_sent: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None


class Vision(Protocol):
    name: str
    model: str

    def read(self, meta: VideoMeta, brand: str) -> VisionCall: ...


# Small print changes very few pixels. A normal "drop unchanged frames" threshold would drop the
# frame where a tiny disclaimer appears, which is exactly what this review is for. So keep any change.
MIN_CHANGE = 0.05


def _frames(meta: VideoMeta, every_s: float, max_frames: int) -> tuple[list[tuple[float, Path]], Path]:
    tmp = Path(tempfile.mkdtemp(prefix="ad_frames_"))
    return sample_keyframes(meta.path, tmp, every_s=every_s, max_frames=max_frames, width=720,
                            min_change=MIN_CHANGE), tmp


class MockVision:
    """Scripted mock: answers for each key frame with what the generator drew in that scene."""

    name = "mock"
    model = "mock"

    def __init__(self, fixture: str | Path, every_s: float = 0.5, max_frames: int = 40):
        self.data = json.loads(Path(fixture).read_text())
        self.every_s, self.max_frames = every_s, max_frames

    def read(self, meta: VideoMeta, brand: str) -> VisionCall:
        scenes = self.data[meta.path.name]
        frames, tmp = _frames(meta, self.every_s, self.max_frames)
        shutil.rmtree(tmp, ignore_errors=True)
        out = []
        for t, _ in frames:
            sc = next((s for s in scenes if s["start_s"] - 1e-6 <= t < s["end_s"] - 1e-6), scenes[-1])
            out.append(FrameReading(t_s=t, texts=[OnScreenText(**x) for x in sc["texts"]],
                                    logo_visible=sc["logo_visible"], logo_box=sc["logo_box"]))
        n = len(frames)
        tin, tout = n * 1000 + 900, n * 120
        return VisionCall(AdReading(frames=out, product="mock"), "mock", n, tin, tout, (tin * 0.30 + tout * 1.20) / 1e6)


class ChatVision:
    def __init__(self, provider: str = "deepseek", model: str | None = None, api_key: str | None = None,
                 every_s: float | None = None, max_frames: int | None = None):
        from .llm import PROVIDERS, ChatClient

        self.llm = ChatClient(provider, api_key)
        self.name = provider
        self.model = model or os.getenv("AD_MODEL_" + provider.upper()) or PROVIDERS[provider]["default_model"]
        self.every_s = float(every_s or os.getenv("AD_FRAME_EVERY_S", "0.5"))
        self.max_frames = int(max_frames or os.getenv("AD_MAX_FRAMES", "40"))

    def read(self, meta: VideoMeta, brand: str) -> VisionCall:
        frames, tmp = _frames(meta, self.every_s, self.max_frames)
        try:
            content = [{"type": "text", "text": f"Video ad for {brand}, {meta.duration_s:.1f}s, "
                                                f"{meta.width}x{meta.height}. {len(frames)} key frames follow."}]
            for t, png in frames:
                content.append({"type": "text", "text": f"Frame at {t:.1f}s"})
                content.append({"type": "image_url", "image_url": {
                    "url": "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode(), "detail": "high"}})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        r = self.llm.json_call(self.model, SYSTEM_PROMPT, content, reading_json_schema(), "ad_reading", max_tokens=8000)
        return VisionCall(AdReading.model_validate_json(r.text), self.model, len(frames), r.input_tokens,
                          r.output_tokens, r.cost_usd)


def default_live_vision(provider: str | None = None, model: str | None = None) -> Vision:
    from .llm import pick_provider

    provider = pick_provider(provider)
    if provider in ("deepseek", "openrouter"):
        return ChatVision(provider, model)
    raise RuntimeError("No API key found. Set DEEPSEEK_API_KEY (or OPENROUTER_API_KEY) in .env, or run with --mock.")
