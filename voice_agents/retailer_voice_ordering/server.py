"""Web server for the shop ordering line. The browser handles speech; the server sees text.

    uvicorn server:app --port 8004      # then open http://localhost:8004 in Chrome or Edge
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
from app.data import CATALOG, Books  # noqa: E402
from app.session import OrderCall  # noqa: E402
from app.tools import price_cart  # noqa: E402

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Retailer Voice Ordering")
CALLS: dict[str, tuple[OrderCall, object]] = {}
DEFAULT = make_brain()


class Start(BaseModel):
    retailer_id: str = "R-101"
    mode: str | None = None


class Utterance(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config() -> dict:
    b = Books()
    return {"default_mode": DEFAULT.name,
            "retailers": {k: {"shop": v["shop"], "owner": v["owner"], "headroom": v["credit_limit"] - v["outstanding"],
                              "credit_hold": v["credit_hold"]} for k, v in b.retailers.items()},
            "catalog": [{"name": i["name"], "aliases": i["aliases"][:3], "price": i["price"], "stock": i["stock"],
                         "case_units": i["case_units"]} for i in CATALOG["items"]],
            "schemes": [s["text"] for s in CATALOG["schemes"]]}


@app.post("/api/calls")
def start(body: Start) -> dict:
    s = OrderCall(retailer_id=body.retailer_id)
    if body.retailer_id not in s.books.retailers:
        raise HTTPException(404, "Unknown retailer")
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
            "cart": price_cart(s), "order": s.placed, "ended": s.ended}
