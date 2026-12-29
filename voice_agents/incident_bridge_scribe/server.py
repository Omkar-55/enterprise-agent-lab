"""Web server for the incident bridge scribe. The browser handles speech; the server sees who spoke and what they said.

    uvicorn server:app --port 8016      # then open http://localhost:8016 in Chrome or Edge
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
from app.data import COMPANY, IC, PEOPLE  # noqa: E402
from app.session import BridgeCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Incident Bridge Scribe")
CALLS: dict[str, tuple[BridgeCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Line(BaseModel):
    speaker: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=1000)


def record(s: BridgeCall) -> dict:
    st = s.st
    return {"incident": st["incident"], "actions": st["actions"], "proposals": st["proposals"], "decisions": st["decisions"],
            "timeline": st["timeline"], "drafts": st["drafts"], "clock": s.now.strftime("%H:%M")}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": COMPANY, "commander": IC,
            "people": [{"name": n, "role": p["role"]} for n, p in PEOPLE.items()]}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    body = body or Start()
    mode = body.mode or DEFAULT.name
    if mode == DEFAULT.name:
        brain = DEFAULT
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    s = BridgeCall()
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name, "record": record(s)}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Line) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    try:
        t = take_turn(brain, s, body.speaker, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls], "record": record(s)}
