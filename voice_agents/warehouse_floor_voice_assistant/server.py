"""Web server for the floor assistant. The browser handles speech; the server sees text.

    uvicorn server:app --port 8001      # then open http://localhost:8001 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, make_brain, speak_bin, take_turn  # noqa: E402
from app.data import WORKERS, Warehouse  # noqa: E402
from app.session import ShiftSession, greeting  # noqa: E402

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Warehouse Floor Voice Assistant")
SESSIONS: dict[str, tuple[ShiftSession, object]] = {}
DEFAULT_BRAIN = make_brain()


class StartShift(BaseModel):
    worker_id: str = "W17"
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    wh = Warehouse()
    bins = [{"bin": b, "spoken": speak_bin(b), "item": wh.items[v["sku"]]["name"], "qty": v["qty"], "check_digits": v["check"]}
            for b, v in sorted(wh.bins.items())]
    return {"default_mode": DEFAULT_BRAIN.name, "model": getattr(DEFAULT_BRAIN, "model", None),
            "workers": WORKERS, "bins": bins}


@app.post("/api/shifts")
def start(body: StartShift) -> dict:
    if body.worker_id not in WORKERS:
        raise HTTPException(400, "Unknown worker")
    mode = body.mode or DEFAULT_BRAIN.name
    if mode == DEFAULT_BRAIN.name:
        brain = DEFAULT_BRAIN
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    s = ShiftSession(worker_id=body.worker_id)
    SESSIONS[s.id] = (s, brain)
    return {"session_id": s.id, "greeting": greeting(WORKERS[body.worker_id]), "mode": brain.name}


@app.post("/api/shifts/{sid}/say")
def say(sid: str, body: Utterance) -> dict:
    if sid not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    s, brain = SESSIONS[sid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(tc) for tc in t.tool_calls],
            "alerts": len(s.wh.pages)}


@app.post("/api/shifts/{sid}/end")
def end(sid: str) -> dict:
    if sid not in SESSIONS:
        raise HTTPException(404, "Unknown session")
    s, _ = SESSIONS.pop(sid)
    s.ended = True
    return s.summary()
