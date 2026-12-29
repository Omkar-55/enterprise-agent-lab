"""FastAPI wiring shared by the demos.

Transport is deliberately boring: the browser POSTs a user message or an A2UI
``action`` to ``/api/turn`` and gets back ``{reply, messages, trace}``, where
``messages`` is a list of A2UI v1.0 messages. A2UI is transport-agnostic; the
same messages can ride on A2A, AG-UI, SSE or WebSockets.

Long-running work: a turn can set ``stream=True``. The browser then opens
``GET /api/stream`` (server-sent events) and the agent's ``stream(session)``
generator yields further turns as the work goes, each validated like any other.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .llm import LLM, get_llm
from .validator import SurfaceValidator

KIT_WEB = Path(__file__).parent / "web"


@dataclass
class Turn:
    reply: str = ""
    messages: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ui_mode: str = "compiled"
    stream: bool = False  # the agent has more to say: the browser should open /api/stream


@dataclass
class Session:
    id: str
    validator: SurfaceValidator = field(default_factory=SurfaceValidator)
    state: dict[str, Any] = field(default_factory=dict)
    surface_counter: int = 0

    def new_surface_id(self, prefix: str) -> str:
        self.surface_counter += 1
        return f"{prefix}-{self.surface_counter}"


class Agent(Protocol):
    title: str
    greeting: str

    def handle(self, session: Session, llm: LLM, message: str | None,
               action: dict | None, data_model: dict | None) -> Turn: ...

    # Optional, for A2UI 1.0 agent functions (callAgentFunction):
    # def call_function(self, session, name, catalog_id, args) -> Any  (raise FunctionError on failure)


class FunctionError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


class TurnRequest(BaseModel):
    sessionId: str | None = None
    message: str | None = None
    action: dict | None = None
    dataModel: dict | None = None
    rpc: dict | None = None  # an A2UI renderer-to-agent callAgentFunction message


def create_app(agent: Agent, static_dir: Path) -> FastAPI:
    app = FastAPI(title=agent.title)
    sessions: dict[str, Session] = {}
    llm = get_llm()

    app.mount("/kit", StaticFiles(directory=KIT_WEB), name="kit")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/api/info")
    def info() -> dict:
        return {"title": agent.title, "provider": llm.provider, "model": llm.model, "greeting": agent.greeting}

    @app.post("/api/turn")
    def turn(req: TurnRequest) -> dict:
        if req.rpc is not None:
            return _function_call(req)
        if not req.message and not req.action:
            raise HTTPException(400, "Send a message, an action or an rpc.")
        if req.action is not None and "action" not in req.action:
            raise HTTPException(400, "action must be an A2UI renderer-to-agent message with an 'action' key.")
        sid = req.sessionId or str(uuid.uuid4())
        session = sessions.setdefault(sid, Session(id=sid))
        started = time.monotonic()
        result = agent.handle(session, llm, req.message, req.action, req.dataModel)
        # Final guardrail: nothing reaches the browser unless the official
        # A2UI library accepts it against the current surface state.
        errors = session.validator.check(result.messages)
        if errors:
            raise HTTPException(500, {"error": "A2UI validation failed", "details": errors})
        return {
            "sessionId": sid,
            "reply": result.reply,
            "messages": result.messages,
            "stream": result.stream,
            "trace": {
                "provider": llm.provider,
                "model": llm.model,
                "uiMode": result.ui_mode,
                "latencyMs": int((time.monotonic() - started) * 1000),
                "notes": result.notes,
                "llmCalls": [c.__dict__ for c in llm.calls[-3:]],
            },
        }

    @app.get("/api/stream")
    def stream(sessionId: str) -> StreamingResponse:
        """Server-sent events for long-running work: one `data:` line per turn, then `{"done": true}`."""
        session = sessions.get(sessionId)
        gen = getattr(agent, "stream", None)
        if session is None or gen is None:
            raise HTTPException(404, "Nothing to stream for this session.")

        def events():
            for t in gen(session):
                errors = session.validator.check(t.messages)
                if errors:
                    yield "data: " + json.dumps({"error": "A2UI validation failed", "details": errors}) + "\n\n"
                    break
                yield "data: " + json.dumps({"reply": t.reply, "messages": t.messages, "notes": t.notes}) + "\n\n"
            yield "data: " + json.dumps({"done": True}) + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    def _function_call(req: TurnRequest) -> dict:
        body = req.rpc.get("callAgentFunction") if isinstance(req.rpc, dict) else None
        if not isinstance(body, dict) or "functionCallId" not in body:
            raise HTTPException(400, "rpc must be an A2UI callAgentFunction message.")
        sid = req.sessionId or str(uuid.uuid4())
        session = sessions.setdefault(sid, Session(id=sid))
        call = body.get("callFunction") or {}
        handler = getattr(agent, "call_function", None)
        try:
            if handler is None:
                raise FunctionError("UNKNOWN_FUNCTION", "This agent has no functions.")
            value = handler(session, call.get("@call"), call.get("catalogId"), call.get("args") or {})
            payload: dict[str, Any] = {"functionCallId": body["functionCallId"], "value": value}
        except FunctionError as exc:
            payload = {"functionCallId": body["functionCallId"], "error": {"code": exc.code, "message": str(exc)}}
        return {"sessionId": sid, "reply": "", "messages": [{"version": "1.0", "agentFunctionResponse": payload}],
                "trace": {"provider": llm.provider, "model": llm.model, "uiMode": "function", "notes": []}}

    return app
