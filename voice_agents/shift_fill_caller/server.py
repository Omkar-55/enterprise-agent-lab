"""Web server for the shift fill caller. The browser handles speech; you play each staff member it calls.

    uvicorn server:app --port 8017      # then open http://localhost:8017 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, dial, make_brain, take_turn  # noqa: E402
from app.data import COMPANY  # noqa: E402
from app.session import FillCampaign  # noqa: E402
from app.tools import eligibility  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Shift Fill Caller")
RUNS: dict[str, tuple[FillCampaign, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def board(s: FillCampaign) -> dict:
    st = s.st
    called = {c["staff_id"]: c for c in st["calls"]}
    staff = []
    for sid, p in st["staff"].items():
        c = called.get(sid)
        staff.append({"id": sid, "name": p["name"], "extras": p["extras_this_month"], "week_hours": p["week_hours"],
                      "status": (c["outcome"] or "on the line") if c else (eligibility(s, sid) or "eligible, waiting")})
    return {"shift": st["shift"], "booked": st["booked"], "staff": staff, "on_line": s.current, "clock": s.now.strftime("%H:%M")}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": COMPANY}


@app.post("/api/campaigns")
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
    s = FillCampaign()
    RUNS[s.id] = (s, brain)
    t = dial(s)
    return {"campaign_id": s.id, "greeting": t.agent, "mode": brain.name, "board": board(s), "call_open": bool(s.current)}


@app.post("/api/campaigns/{cid}/next")
def next_call(cid: str) -> dict:
    if cid not in RUNS:
        raise HTTPException(404, "Unknown campaign")
    s, _ = RUNS[cid]
    if s.current:
        raise HTTPException(409, "A call is still open")
    t = dial(s)
    return {"greeting": t.agent, "board": board(s), "call_open": bool(s.current), "ended": s.ended}


@app.post("/api/campaigns/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in RUNS:
        raise HTTPException(404, "Unknown campaign")
    s, brain = RUNS[cid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls], "board": board(s), "call_open": bool(s.current)}
