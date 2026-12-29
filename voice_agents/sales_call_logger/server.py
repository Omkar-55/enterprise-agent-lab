"""Web server for the sales call logger. The browser handles speech; you play the rep after a meeting.

    uvicorn server:app --port 8020      # then open http://localhost:8020 in Chrome or Edge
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
from app.data import CRM  # noqa: E402
from app.session import DebriefCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Sales Call Logger")
RUNS: dict[str, tuple[DebriefCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


def view(s: DebriefCall) -> dict:
    acc = s.st["accounts"].get(s.st["account"] or "")
    return {"account": acc["name"] if acc else None, "opportunity": acc["opportunity"] if acc else None, "pending": s.st["pending"],
            "quotes": s.st["quotes"], "saved": s.st["saved"], "ended": s.st["ended"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": CRM["company"], "rep": CRM["rep"]["name"],
            "accounts": [{"name": a["name"], "owner": a["owner"], "stage": a["opportunity"]["stage"]} for a in CRM["accounts"].values()]}


@app.post("/api/debriefs")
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
    s = DebriefCall()
    RUNS[s.id] = (s, brain)
    return {"debrief_id": s.id, "greeting": s.greeting(), "mode": brain.name, **view(s)}


@app.post("/api/debriefs/{did}/say")
def say(did: str, body: Utterance) -> dict:
    if did not in RUNS:
        raise HTTPException(404, "Unknown debrief")
    s, brain = RUNS[did]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "tool_calls": [asdict(x) for x in t.tool_calls], **view(s)}
