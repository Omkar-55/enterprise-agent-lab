"""Quote desk MCP server with an MCP App: the procurement comparison inside any MCP client.

Tools:
  compare_quotes(price, delivery, warranty, rating)  -> ranked, like-for-like comparison (shown by the MCP App)
  read_quote(vendor)                                 -> one vendor's quote text and what was read from it
  prepare_award(vendor, justification)               -> award draft with policy problems and approvers

`compare_quotes` declares `_meta.ui.resourceUri`, so a client that supports MCP
Apps (the `ui://` extension) shows `mcp_app.html` in a sandboxed iframe, where
the buyer can move weights and prepare the award. Clients without MCP Apps still
get the structured result. Quotes are read by the same rules as the A2UI demo;
this server calls no model and sends nothing.

Run it for an MCP client over stdio:  python mcp_server.py
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from pydantic import BaseModel  # noqa: E402

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from extract import rule_extract  # noqa: E402
from procurement import (DEFAULT_WEIGHTS, QUOTES, RFQ, TODAY, VENDORS, award_rules, evaluate, inr,  # noqa: E402
                         landed_cost, score)

UI_URI = "ui://quote-desk/comparison"
APP_HTML = HERE / "mcp_app.html"


class Check(BaseModel):
    name: str
    state: str  # pass | fail | missing
    detail: str


class Row(BaseModel):
    vendor: str
    name: str
    rank: int
    score: float
    compliant: bool
    landed: str
    per_unit: str
    delivery_days: int | None
    warranty_years: int | None
    rating: float
    checks: list[Check]
    steps: list[str]


class Comparison(BaseModel):
    rfq: str
    title: str
    budget: str
    weights: dict[str, float]
    recommended: str
    rows: list[Row]


class QuoteView(BaseModel):
    vendor: str
    name: str
    text: str
    read: dict


class AwardDraft(BaseModel):
    ok: bool
    vendor: str
    problems: list[str]
    approvers: list[str]
    summary: str


def _quotes():
    return {v: rule_extract(v, t, TODAY) for v, t in QUOTES.items()}


def comparison(weights: dict[str, float]) -> tuple[Comparison, list]:
    quotes = _quotes()
    ranked = score([evaluate(q) for q in quotes.values()], quotes, weights)
    rows = []
    for e in ranked:
        q = quotes[e.vendor]
        rows.append(Row(vendor=e.vendor, name=VENDORS[e.vendor]["name"], rank=e.rank, score=e.score,
                        compliant=e.compliant, landed=inr(e.landed_inr), per_unit=inr(e.unit_inr),
                        delivery_days=q.delivery_days, warranty_years=q.warranty_years,
                        rating=VENDORS[e.vendor]["rating"],
                        checks=[Check(name=n, state=s, detail=d) for n, s, d in e.checks],
                        steps=landed_cost(q)[2]))
    best = next((r for r in rows if r.compliant), None)
    return Comparison(rfq=RFQ["id"], title=RFQ["title"], budget=inr(RFQ["budget_inr"]), weights=weights,
                      recommended=best.vendor if best else "", rows=rows), ranked


def build_server() -> MCPServer:
    srv = MCPServer("quote-desk", instructions="Compare vendor quotes like for like and prepare an award for "
                                               "approval. Nothing is sent or ordered.")

    @srv.tool(meta={"ui": {"resourceUri": UI_URI, "visibility": ["model", "app"]}})
    def compare_quotes(price: float = 50, delivery: float = 20, warranty: float = 10, rating: float = 20) -> Comparison:
        """Rank the vendor quotes for the open RFQ on landed cost (GST, currency, warranty top-up and payment
        terms priced in), delivery, warranty and vendor rating. Weights are relative; quotes that fail the RFQ
        rank last with a score of 0."""
        weights = {"price": price, "delivery": delivery, "warranty": warranty, "rating": rating}
        if any(w < 0 for w in weights.values()) or not any(weights.values()):
            raise ToolError("Weights must be zero or more, and at least one above zero.")
        return comparison(weights)[0]

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def read_quote(vendor: str) -> QuoteView:
        """Show one vendor's quote as received and the fields read from it."""
        if vendor not in QUOTES:
            raise ToolError(f"No quote from '{vendor}'. Vendors: {', '.join(QUOTES)}.")
        q = rule_extract(vendor, QUOTES[vendor], TODAY)
        read = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in vars(q).items()
                if k not in ("vendor", "source", "dropped")}
        return QuoteView(vendor=vendor, name=VENDORS[vendor]["name"], text=QUOTES[vendor], read=read)

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def prepare_award(vendor: str, justification: str = "", price: float = 50, delivery: float = 20,
                      warranty: float = 10, rating: float = 20) -> AwardDraft:
        """Check an award against purchasing policy and draft it for approval. It is a draft: nothing is sent,
        ordered or approved. Choosing anyone but the top-scored compliant vendor needs a justification."""
        if vendor not in VENDORS:
            raise ToolError(f"Unknown vendor '{vendor}'. Vendors: {', '.join(VENDORS)}.")
        weights = {"price": price, "delivery": delivery, "warranty": warranty, "rating": rating}
        _, ranked = comparison(weights)
        problems, approvers = award_rules(ranked, vendor, justification)
        e = next(x for x in ranked if x.vendor == vendor)
        summary = (f"Award {RFQ['id']} ({RFQ['title']}) to {VENDORS[vendor]['name']} at {inr(e.landed_inr)} landed. "
                   f"Needs approval from {' and '.join(approvers)}." if not problems else
                   "Not ready: " + " ".join(problems))
        return AwardDraft(ok=not problems, vendor=vendor, problems=problems, approvers=approvers, summary=summary)

    @srv.resource(UI_URI, mime_type="text/html;profile=mcp-app",
                  description="Quote comparison with weights and an award draft (MCP App).")
    def comparison_app() -> str:
        return APP_HTML.read_text(encoding="utf-8")

    return srv


if __name__ == "__main__":
    build_server().run()
