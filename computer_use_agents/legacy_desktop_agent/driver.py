"""A computer use driver for the KESTREL/400 terminal, on Anthropic's computer toolset (`computer_toolset_20260801`).

The agent sees exactly what a person at the terminal sees: a 960 x 576 screenshot. It acts with clicks
and keys. There is no DOM, no accessibility tree and no screen-text API in what it is offered.

The same class shape drives a real desktop: swap the `Kestrel400` calls for screenshots and input on a
virtual machine (for example xdotool + a screen grab on a Linux VM, or a terminal emulator's own API).
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

from anthropic.tools import ToolError
from anthropic.tools.computer import BetaAbstractComputerToolset20260801, BetaComputerCursorPositionResult, BetaScreenshotResult

from cua_kit.audit import AuditLog

from .terminal.kestrel400 import CELL_H, CELL_W, HEIGHT, WIDTH, Kestrel400


class TerminalComputer(BetaAbstractComputerToolset20260801):
    def __init__(self, app: Kestrel400, *, audit: AuditLog | None = None, record_frames: bool = True, **options: Any) -> None:
        super().__init__(configs={"zoom": {"enabled": True}}, **options)
        self.app = app
        self.audit = audit or AuditLog(None)
        self.frames: list[Any] = []
        self.record_frames = record_frames
        self._snap()

    # -- helpers ---------------------------------------------------------------------------------

    def _snap(self) -> None:
        if self.record_frames:
            self.frames.append(self.app.render())

    def _png(self, img) -> BetaScreenshotResult:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return BetaScreenshotResult(data=base64.b64encode(buf.getvalue()).decode(), media_type="image/png")

    def save_gif(self, path: Path, ms: int = 450) -> Path | None:
        if len(self.frames) < 2:
            return None
        frames = [f.resize((WIDTH // 2, HEIGHT // 2)) for f in self.frames]
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=ms, loop=0, optimize=True)
        return path

    def execute(self, context, name, input):  # type: ignore[override]
        started = time.monotonic()
        call_id = context.tool_use.id if context.tool_use else None
        logged = input.model_dump(exclude_none=True) if hasattr(input, "model_dump") else dict(input)
        try:
            result = super().execute(context, name, input)
        except Exception as exc:
            self.audit.call(call_id, name, logged, ok=False, ms=int((time.monotonic() - started) * 1000), url=self.app.screen.id, error=str(exc)[:200])
            raise
        self.audit.call(call_id, name, logged, ok=True, ms=int((time.monotonic() - started) * 1000), url=self.app.screen.id)
        if name not in ("screenshot", "zoom", "cursor_position", "wait"):
            self._snap()
        return result

    # -- members ---------------------------------------------------------------------------------

    def screenshot(self, context, input) -> BetaScreenshotResult:
        return self._png(self.app.render())

    def zoom(self, context, input) -> BetaScreenshotResult:
        x0, y0, x1, y1 = [int(v) for v in input.region]
        if not (0 <= x0 < x1 <= WIDTH and 0 <= y0 < y1 <= HEIGHT):
            raise ToolError(f"zoom region must lie inside the {WIDTH}x{HEIGHT} screen with x0 < x1 and y0 < y1")
        crop = self.app.render().crop((x0, y0, x1, y1))
        scale = max(1, min(4, int(min(WIDTH / (x1 - x0), HEIGHT / (y1 - y0)))))
        return self._png(crop.resize(((x1 - x0) * scale, (y1 - y0) * scale)))

    def left_click(self, context, input) -> str | None:
        if not input.coordinate:
            return None
        x, y = input.coordinate
        if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            raise ToolError(f"({x}, {y}) is outside the {WIDTH}x{HEIGHT} screen")
        self.app.click(int(x), int(y))
        return None

    def mouse_move(self, context, input) -> str | None:
        return None

    def type(self, context, input) -> str | None:  # noqa: A003
        self.app.type_text(input.text)
        return None

    def key(self, context, input) -> str | None:
        for _ in range(input.repeat or 1):
            for chord in input.text.split(" "):
                if chord:
                    self.app.key(chord)
        return None

    def wait(self, context, input) -> str | None:
        return None

    def cursor_position(self, context, input) -> BetaComputerCursorPositionResult:
        r, c = self.app.cursor
        return BetaComputerCursorPositionResult(x=c * CELL_W + CELL_W // 2, y=r * CELL_H + CELL_H // 2)
