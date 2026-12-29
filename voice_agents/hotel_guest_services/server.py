"""Web server for the guest services line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8009      # then open http://localhost:8009 in Chrome or Edge
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

load_dotenv()

from app.brains import LLMBrain, MockBrain, make_brain, take_turn  # noqa: E402
from app.data import H, HOTEL, NOW  # noqa: E402
from app.session import GuestCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Hotel Guest Services")
CALLS: dict[str, tuple[GuestCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    mode: str | None = None
    room: str | None = "304"
    time: str | None = None        # "HH:MM" on the demo day


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: GuestCall) -> dict:
    h = s.hotel
    return {"tickets": h["tickets"], "folio": h["folio"], "wakeups": h["wakeups"], "messages": h["messages"],
            "late_checkout": {r: g["late_checkout"] for r, g in h["rooms"].items() if g.get("late_checkout")},
            "verified": s.verified, "room": s.room}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "hotel": HOTEL, "now": NOW.strftime("%a %d %b %Y, %H:%M"),
            "rooms": [{"room": r, "surname": g["surname"], "loyalty": g["loyalty"], "checkout": g["checkout"],
                       "charges_to_room": g["incidentals"]} for r, g in H["rooms"].items()],
            "menu": {k: {n: v["price"] for n, v in items.items()} for k, items in H["menu"].items()},
            "occupancy": H["occupancy"]}


@app.post("/api/calls")
def start(body: Start | None = None) -> dict:
    body = body or Start()
    if body.room and body.room not in H["rooms"]:
        raise HTTPException(404, "Unknown room")
    now = NOW if not body.time else datetime.combine(NOW.date(), datetime.strptime(body.time, "%H:%M").time())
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
    s = GuestCall(room=body.room or None, now=now)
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
    return {"reply": t.agent, "latency_ms": t.latency_ms, "tool_calls": [asdict(x) for x in t.tool_calls],
            "ended": s.ended, "record": record(s), "summary": s.summary() if s.ended else None}
