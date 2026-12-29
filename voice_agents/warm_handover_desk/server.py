"""Web server for the warm handover desk. You play both the caller and the specialist on the whisper line.

    uvicorn server:app --port 8019      # then open http://localhost:8019 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, colleague_turn, make_brain, take_turn  # noqa: E402
from app.data import DESK  # noqa: E402
from app.session import HandoverCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Warm Handover Desk")
RUNS: dict[str, tuple[HandoverCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def view(s: HandoverCall) -> dict:
    h = s.st["handover"] or {}
    return {"brief": h.get("brief"), "handover": h.get("status"), "colleague": h.get("colleague"), "outcome": s.st["outcome"],
            "callback": s.st["callback"], "verified": s.st["verified"], "colleague_qa": s.st["colleague_qa"], "ended": s.ended}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": DESK["company"],
            "customers": [{"account": k, "name": v["name"], "postcode": v["postcode"]} for k, v in DESK["customers"].items()]}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    mode = (body.mode if body else None) or DEFAULT.name
    if mode == DEFAULT.name:
        brain = DEFAULT
    elif mode == "mock":
        brain = MockBrain()
    else:
        try:
            brain = LLMBrain()
        except Exception as e:
            raise HTTPException(400, f"LLM mode unavailable: {e}") from e
    s = HandoverCall()
    RUNS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name, **view(s)}


def _get(cid: str):
    if cid not in RUNS:
        raise HTTPException(404, "Unknown call")
    return RUNS[cid]


@app.post("/api/calls/{cid}/caller")
def caller(cid: str, body: Utterance) -> dict:
    s, brain = _get(cid)
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "tool_calls": [asdict(x) for x in t.tool_calls], **view(s)}


@app.post("/api/calls/{cid}/colleague")
def colleague(cid: str, body: Utterance) -> dict:
    s, _ = _get(cid)
    w, said = colleague_turn(s, body.text)
    return {"whisper": w.agent, "to_caller": said.agent if said else None, **view(s)}
