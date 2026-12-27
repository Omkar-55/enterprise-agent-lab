"""Web server for the voice desk.

The browser does speech-to-text and text-to-speech (Web Speech API), so the server
only sees text. That keeps the demo runnable with zero audio infrastructure; see the
README for how to swap in a streaming voice stack for production.

    uvicorn server:app --port 8000      # then open http://localhost:8000 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, make_brain, take_turn  # noqa: E402
from app.data import Store  # noqa: E402
from app.session import GREETING, CallSession  # noqa: E402

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Order Support Voice Desk")

CALLS: dict[str, tuple[CallSession, object]] = {}
DEFAULT_BRAIN = make_brain()


class StartCall(BaseModel):
    mode: str | None = Field(default=None, description="'llm' or 'mock'; omit for the server default")


class TurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def _sample_cards() -> list[dict]:
    store = Store()
    out = []
    for oid, o in sorted(store.orders.items()):
        c = store.customers[o["customer_id"]]
        out.append({
            "order_id": oid,
            "phone_last4": c["phone"][-4:],
            "status": o["status"],
            "items": [i["name"] for i in o["items"]],
        })
    return out


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {
        "default_mode": DEFAULT_BRAIN.name,
        "model": getattr(DEFAULT_BRAIN, "model", None),
        "samples": _sample_cards(),
    }


@app.post("/api/calls")
def start_call(body: StartCall | None = None) -> dict:
    mode = (body.mode if body else None) or DEFAULT_BRAIN.name
    if mode == DEFAULT_BRAIN.name:
        brain = DEFAULT_BRAIN
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:  # missing SDK or credentials
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    session = CallSession()
    CALLS[session.id] = (session, brain)
    return {"call_id": session.id, "greeting": GREETING, "mode": brain.name}


@app.post("/api/calls/{call_id}/turn")
def turn(call_id: str, body: TurnIn) -> dict:
    if call_id not in CALLS:
        raise HTTPException(404, "Unknown call")
    session, brain = CALLS[call_id]
    if session.ended:
        raise HTTPException(409, "Call already ended")
    try:
        t = take_turn(brain, session, body.text)
    except Exception as e:  # e.g. network or auth errors from the model API
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {
        "reply": t.agent,
        "latency_ms": t.latency_ms,
        "tool_calls": [asdict(tc) for tc in t.tool_calls],
        "verified": bool(session.verified_orders),
        "handoff": session.handoff_reason,
        "ended": session.ended,
    }


@app.post("/api/calls/{call_id}/end")
def end_call(call_id: str) -> dict:
    if call_id not in CALLS:
        raise HTTPException(404, "Unknown call")
    session, _ = CALLS.pop(call_id)
    session.ended = True
    return session.summary()
