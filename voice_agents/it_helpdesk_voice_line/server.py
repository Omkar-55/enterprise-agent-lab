"""Web server for the IT service desk voice line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8012      # then open http://localhost:8012 in Chrome or Edge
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
from app.data import COMPANY, D, NOW  # noqa: E402
from app.session import DeskCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="IT Service Desk Voice Line")
CALLS: dict[str, tuple[DeskCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: DeskCall) -> dict:
    o = s.org
    return {"employee_id": s.employee_id, "verified": s.verified, "pushes": s.memory.get("pushes", 0), "resets": o["resets"],
            "unlocks": o["unlocks"], "access_requests": o["access_requests"], "incidents": o["incidents"], "revoked": o["revoked"],
            "tickets": o["tickets"]}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": COMPANY, "now": NOW.strftime("%a %d %b %Y, %H:%M"),
            "employees": [{"employee_id": k, "name": e["name"], "dept": e["dept"], "device": e["device"], "status": e["status"],
                           "locked": e["locked"], "title": e.get("title", "")} for k, e in D["employees"].items()]}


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
    s = DeskCall()
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name, "record": record(s)}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "heard": t.user, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "record": record(s), "summary": s.summary() if s.ended else None}
