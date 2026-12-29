"""Web server for the service booking line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8005      # then open http://localhost:8005 in Chrome or Edge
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
from app.data import BAYS, CENTRE, SERVICES, TECHS, TODAY, Shop  # noqa: E402
from app.session import BookingCall  # noqa: E402

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Vehicle Service Booking")
CALLS: dict[str, tuple[BookingCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    shop = Shop()
    return {"default_mode": DEFAULT.name, "centre": CENTRE, "today": TODAY.isoformat(),
            "vehicles": [{"registration": k, "owner": v["owner"], "model": v["model"], "fuel": v["fuel"]} for k, v in shop.vehicles.items()],
            "services": {k: {"label": v["label"], "minutes": v["minutes"], "bay": v["bay"], "skill": v["skill"]} for k, v in SERVICES.items()},
            "bays": BAYS, "techs": {k: {"name": v["name"], "skills": sorted(v["skills"])} for k, v in TECHS.items()}}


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
    s = BookingCall()
    CALLS[s.id] = (s, brain)
    return {"call_id": s.id, "greeting": s.greeting(), "mode": brain.name}


@app.post("/api/calls/{cid}/say")
def say(cid: str, body: Utterance) -> dict:
    if cid not in CALLS:
        raise HTTPException(404, "Unknown call")
    s, brain = CALLS[cid]
    try:
        t = take_turn(brain, s, body.text)
    except Exception as e:
        raise HTTPException(502, f"Agent error: {type(e).__name__}: {e}") from e
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "summary": s.summary() if s.ended else None}
