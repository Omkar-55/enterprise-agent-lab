"""Video understanding backends.

- GeminiAnalyzer: uploads the recording to the Gemini Files API and asks for a
  structured SOP draft through the Interactions API.
- MockAnalyzer: replays a saved model response so the whole pipeline runs with
  no key, no network and no cost (used by tests and the demo).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .schemas import SOPDraft, draft_json_schema
from .video import VideoMeta

SYSTEM_PROMPT = """You are a process documentation analyst for an enterprise operations team.
You watch screen recordings of employees doing a task in a business application and
write a standard operating procedure (SOP) that a new joiner could follow without the video.

Rules:
- One step per distinct user action (click, type, select, upload, submit). Merge pure mouse movement into the next action.
- Write `action` as a short imperative sentence starting with a verb ("Click Approve", "Enter the PO number").
- `timestamp` is MM:SS of the moment the action happens. Timestamps must increase.
- `expected_result` is what the screen shows right after the action, so a reader can check they are on track.
- Set `sensitive_data` true when a name with an account number, a bank or card number, a tax ID, an email
  address, a phone number or a salary is readable on screen at that moment, and give `sensitive_box`
  as [ymin, xmin, ymax, xmax] on a 0-1000 grid around it so it can be blurred.
- `confidence` is how sure you are the step is right (0-1). Lower it when the screen is unclear.
- Do not invent steps you cannot see. Put anything unclear (a skipped screen, a decision rule the
  user seems to apply silently) in `open_questions`.
"""

USER_PROMPT = """Watch this screen recording ({duration}) and produce the SOP as JSON.
The video is {width}x{height}. Use MM:SS timestamps."""


@dataclass
class AnalysisResult:
    draft: SOPDraft
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    raw_text: str = ""
    notes: list[str] = field(default_factory=list)
    cost_usd: float | None = None  # set when the provider reports the real cost


class Analyzer(Protocol):
    name: str

    def analyze(self, meta: VideoMeta) -> AnalysisResult: ...


class MockAnalyzer:
    """Replays `<video>.mock.json` (or an explicit fixture path)."""

    name = "mock"

    def __init__(self, fixture: str | Path | None = None):
        self.fixture = Path(fixture) if fixture else None

    def analyze(self, meta: VideoMeta) -> AnalysisResult:
        fixture = self.fixture or meta.path.with_suffix(".mock.json")
        if not fixture.exists():
            raise FileNotFoundError(
                f"Mock mode needs a saved response at {fixture}. Run in live mode once with "
                "--save-raw to create one, or pass --mock-fixture."
            )
        raw = fixture.read_text()
        # Rough token estimate so the cost report is meaningful in mock mode too:
        # ~100 tokens per second of video at low media resolution, per the Gemini docs.
        est_in = int(meta.duration_s * 100) + 600
        return AnalysisResult(
            draft=SOPDraft.model_validate_json(raw), model="mock", input_tokens=est_in,
            output_tokens=len(raw) // 4, raw_text=raw, notes=["mock response, token counts estimated"],
        )


class GeminiAnalyzer:
    name = "gemini"

    def __init__(self, model: str | None = None, api_key: str | None = None,
                 media_resolution: str | None = None, fps: float | None = None,
                 upload_timeout_s: int = 300):
        try:
            from google import genai
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("pip install google-genai") from e
        key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env or use --mock.")
        self.client = genai.Client(api_key=key)
        self.model = model or os.getenv("SOP_MODEL", "gemini-3.5-flash")
        self.media_resolution = (media_resolution or os.getenv("SOP_MEDIA_RESOLUTION", "low")).lower()
        self.fps = float(fps or os.getenv("SOP_FPS", "1"))
        self.upload_timeout_s = upload_timeout_s

    def _upload(self, path: Path):
        f = self.client.files.upload(file=str(path))
        deadline = time.time() + self.upload_timeout_s
        while not f.state or f.state.name != "ACTIVE":
            if f.state and f.state.name == "FAILED":
                raise RuntimeError(f"Gemini could not process {path.name}")
            if time.time() > deadline:
                raise TimeoutError(f"Video still processing after {self.upload_timeout_s}s")
            time.sleep(3)
            f = self.client.files.get(name=f.name)
        return f

    def analyze(self, meta: VideoMeta) -> AnalysisResult:
        t0 = time.time()
        f = self._upload(meta.path)
        video_part = {
            "type": "video", "uri": f.uri, "mime_type": f.mime_type,
            "processing": {"type": "static", "fps": self.fps},
            "resolution": self.media_resolution,
        }
        prompt = USER_PROMPT.format(
            duration=f"{int(meta.duration_s)}s", width=meta.width, height=meta.height
        )
        notes: list[str] = []
        try:
            resp = self.client.interactions.create(
                model=self.model,
                system_instruction=SYSTEM_PROMPT,
                input=[video_part, {"type": "text", "text": prompt}],
                response_format={"type": "text", "mime_type": "application/json", "schema": draft_json_schema()},
            )
        finally:
            try:
                self.client.files.delete(name=f.name)  # do not leave recordings on Google's side
            except Exception as e:  # pragma: no cover
                notes.append(f"could not delete uploaded file: {e}")
        text = resp.output_text or ""
        draft = SOPDraft.model_validate_json(_strip_fences(text))
        usage = resp.usage
        return AnalysisResult(
            draft=draft, model=self.model,
            input_tokens=getattr(usage, "total_input_tokens", 0) or 0,
            output_tokens=(getattr(usage, "total_output_tokens", 0) or 0)
            + (getattr(usage, "total_thought_tokens", 0) or 0),
            latency_s=time.time() - t0, raw_text=text, notes=notes,
        )


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    # Validate it parses before pydantic so errors are readable
    json.loads(t)
    return t


class OpenRouterAnalyzer:
    """Default live backend: sends the (shrunk) video inline to a Gemini model via OpenRouter."""

    name = "openrouter"

    def __init__(self, model: str | None = None, api_key: str | None = None, max_upload_mb: float = 15.0):
        from .openrouter import OpenRouterClient

        self.or_client = OpenRouterClient(api_key)
        self.model = model or os.getenv("SOP_OPENROUTER_MODEL", "google/gemini-3.5-flash")
        self.max_upload_mb = float(os.getenv("SOP_MAX_UPLOAD_MB", max_upload_mb))

    def analyze(self, meta: VideoMeta) -> AnalysisResult:
        import base64
        import tempfile

        from .video import shrink_video

        notes: list[str] = []
        path = meta.path
        if meta.size_mb > self.max_upload_mb:
            path = shrink_video(meta.path, Path(tempfile.mkdtemp()) / "upload.mp4")
            notes.append(f"shrunk {meta.size_mb:.1f} MB -> {path.stat().st_size / 1e6:.1f} MB before upload")
        b64 = base64.b64encode(path.read_bytes()).decode()
        prompt = USER_PROMPT.format(duration=f"{int(meta.duration_s)}s", width=meta.width, height=meta.height)
        content = [
            {"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{b64}"}},
            {"type": "text", "text": prompt},
        ]
        r = self.or_client.json_call(self.model, SYSTEM_PROMPT, content, draft_json_schema(), "sop_draft",
                                     max_tokens=8000)
        return AnalysisResult(
            draft=SOPDraft.model_validate_json(r.text), model=self.model, input_tokens=r.input_tokens,
            output_tokens=r.output_tokens, latency_s=r.latency_s, raw_text=r.text, notes=notes, cost_usd=r.cost_usd,
        )


def default_live_analyzer(provider: str | None = None, model: str | None = None) -> Analyzer:
    """openrouter if OPENROUTER_API_KEY is set, else gemini if GEMINI_API_KEY is set."""
    provider = provider or ("openrouter" if os.getenv("OPENROUTER_API_KEY") else
                            "gemini" if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")) else None)
    if provider == "openrouter":
        return OpenRouterAnalyzer(model=model)
    if provider == "gemini":
        return GeminiAnalyzer(model=model)
    raise RuntimeError("No API key found. Set OPENROUTER_API_KEY (or GEMINI_API_KEY) in .env, or run with --mock.")
