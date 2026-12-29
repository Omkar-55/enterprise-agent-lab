"""Web server for the courier pickup line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8014      # then open http://localhost:8014 in Chrome or Edge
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
from app.data import C, COMPANY, NOW  # noqa: E402
from app.session import PickupCall  # noqa: E402

ROOT = Path(__file__).parent
app = FastAPI(title="Courier Pickup Line")
CALLS: dict[str, tuple[PickupCall, object]] = {}
DEFAULT = make_brain()
NUMBERS = list(C["customers"]) + ["9900011111"]


class Start(BaseModel):
    mode: str | None = None
    caller_id: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


def record(s: PickupCall) -> dict:
    st, m = s.st, s.memory
    q = m.get("quote") or {}
    draft = {k: v for k, v in {"contents": m.get("contents"), "to_pincode": m.get("to_pin"), "weight_kg": m.get("weight"),
                               "chargeable_kg": q.get("chargeable_kg"), "price": q.get("price"), "slot": m.get("slot")}.items() if v}
    return {"draft": draft, "bookings": st["bookings"], "cancellations": st["cancellations"], "reschedules": st["reschedules"],
            "issues": st["issues"], "freight_callbacks": st["freight_callbacks"], "refused": m.get("prohibited")}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/config")
def config() -> dict:
    return {"default_mode": DEFAULT.name, "company": COMPANY, "now": NOW.strftime("%a %d %b %Y, %H:%M"), "numbers": NUMBERS,
            "customers": [{"phone": k, "name": c["name"], "addresses": {n: f"{a['line']} ({a['pincode']})" for n, a in c["addresses"].items()}}
                          for k, c in C["customers"].items()],
            "shipments": [{"awb": k, **{x: v for x, v in sh.items()}} for k, sh in C["shipments"].items()]}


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
    s = PickupCall(caller_id=body.caller_id or "9845012345")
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
