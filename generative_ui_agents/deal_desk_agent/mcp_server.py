"""Deal desk MCP server with an MCP App: price a B2B software deal inside any MCP client.

Tools:
  price_deal(...)            -> priced quote: lines, ACV, TCV, discount off list, margin, who must approve
  structure_options(...)     -> other ways to reach the discount the customer asked for, cheapest approval first
  submit_for_approval(...)   -> approval request draft (needs a reason above the rep's own authority)

`price_deal` declares `_meta.ui.resourceUri`, so a client that supports MCP Apps
shows `mcp_app.html`: the rep moves sliders for discount, term and payment, and
the view re-prices through `price_deal` and changes in front of them (approver,
margin warning, chain). The price book and policy are the same as the A2UI demo.
Nothing is sent to a customer or an approver; the server calls no model.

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

from pricing import APPROVAL_TIERS, MARGIN_FLOOR, Config, inr, options_for_target, price  # noqa: E402

UI_URI = "ui://deal-desk/quote"
APP_HTML = HERE / "mcp_app.html"
CHAIN = [name for _, name in APPROVAL_TIERS]
ADDONS = {"analytics", "api", "premium_support"}


class QuoteLine(BaseModel):
    item: str
    qty: float
    list_total: str
    net_total: str
    note: str


class Quote(BaseModel):
    sites: int
    users: int
    addons: list[str]
    term_years: int
    payment: str
    discount_pct: float
    services_discount_pct: float
    lines: list[QuoteLine]
    acv: str
    tcv: str
    list_acv: str
    effective_discount_pct: float
    margin_pct: float
    margin_floor_pct: float
    below_floor: bool
    approver: str
    approval_chain: list[str]
    problems: list[str]
    notes: list[str]


class Option(BaseModel):
    term_years: int
    payment: str
    discount_pct: float
    effective_discount_pct: float
    acv: str
    margin_pct: float
    approver: str


class Options(BaseModel):
    target_pct: float
    current_approver: str
    options: list[Option]


class ApprovalDraft(BaseModel):
    ok: bool
    problems: list[str]
    approvers: list[str]
    summary: str


def _config(sites: int, users: int, addons: list[str], term_years: int, payment: str,
            discount_pct: float, services_discount_pct: float) -> Config:
    bad = [a for a in addons if a not in ADDONS]
    if bad:
        raise ToolError(f"Unknown add-on {', '.join(bad)}. Add-ons: {', '.join(sorted(ADDONS))}.")
    if sites < 1 or users < 1:
        raise ToolError("Sites and users must be at least 1.")
    if not 0 <= discount_pct <= 50:
        raise ToolError("Discount must be between 0 and 50 percent.")
    if term_years not in (1, 2, 3):
        raise ToolError("Term must be 1, 2 or 3 years.")
    if payment not in ("annual", "quarterly"):
        raise ToolError("Payment must be annual or quarterly.")
    return Config(sites, users, list(addons), term_years, payment, discount_pct / 100, services_discount_pct / 100)


def _chain(approver: str) -> list[str]:
    level = CHAIN.index(approver)
    return CHAIN[1:level + 1] if level else []


def quote(c: Config) -> Quote:
    d = price(c)
    return Quote(sites=c.sites, users=c.users, addons=c.addons, term_years=c.term_years, payment=c.payment,
                 discount_pct=round(c.discount * 100, 1), services_discount_pct=round(c.services_discount * 100, 1),
                 lines=[QuoteLine(item=l.item, qty=l.qty, list_total=inr(l.list_total), net_total=inr(l.net_total),
                                  note=l.note) for l in d.lines],
                 acv=inr(d.acv), tcv=inr(d.tcv), list_acv=inr(d.list_acv),
                 effective_discount_pct=round(d.effective_discount * 100, 1), margin_pct=round(d.margin * 100, 1),
                 margin_floor_pct=MARGIN_FLOOR * 100, below_floor=d.margin < MARGIN_FLOOR,
                 approver=d.approver, approval_chain=_chain(d.approver), problems=d.problems, notes=d.notes)


def build_server() -> MCPServer:
    srv = MCPServer("deal-desk", instructions="Price B2B software deals against the price book and discount policy, "
                                              "find structures that need less approval, and draft approval requests. "
                                              "Nothing is sent to customers or approvers.")

    @srv.tool(meta={"ui": {"resourceUri": UI_URI, "visibility": ["model", "app"]}})
    def price_deal(sites: int = 6, users: int = 180, addons: list[str] | None = None, term_years: int = 1,
                   payment: str = "annual", discount_pct: float = 0, services_discount_pct: float = 0) -> Quote:
        """Price a warehouse platform deal. Volume and multi-year discounts are automatic; the extra discount the
        rep gives decides the approver (up to 10% the rep, 20% sales manager, 30% VP sales, above that the CFO),
        and a gross margin under 60% always needs the CFO. Services can't be discounted more than 10%."""
        return quote(_config(sites, users, addons or [], term_years, payment, discount_pct, services_discount_pct))

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def structure_options(target_pct: float, sites: int = 6, users: int = 180, addons: list[str] | None = None,
                          term_years: int = 1, payment: str = "annual", discount_pct: float = 0,
                          services_discount_pct: float = 0) -> Options:
        """Other ways to reach `target_pct` off list (a longer term, a different payment schedule), each with the
        smallest extra discount that gets there, sorted by who has to approve."""
        if not 0 < target_pct <= 50:
            raise ToolError("Target discount must be above 0 and at most 50 percent.")
        c = _config(sites, users, addons or [], term_years, payment, discount_pct, services_discount_pct)
        opts = options_for_target(c, target_pct / 100)
        return Options(target_pct=target_pct, current_approver=price(c).approver,
                       options=[Option(term_years=o.term_years, payment=o.payment, discount_pct=round(o.discount * 100, 1),
                                       effective_discount_pct=round(d.effective_discount * 100, 1), acv=inr(d.acv),
                                       margin_pct=round(d.margin * 100, 1), approver=d.approver) for o, d in opts])

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def submit_for_approval(customer: str, justification: str = "", sites: int = 6, users: int = 180,
                            addons: list[str] | None = None, term_years: int = 1, payment: str = "annual",
                            discount_pct: float = 0, services_discount_pct: float = 0) -> ApprovalDraft:
        """Draft the approval request for this deal. Above the rep's own authority it needs a written reason.
        It is a draft: nothing is sent to an approver or the customer."""
        c = _config(sites, users, addons or [], term_years, payment, discount_pct, services_discount_pct)
        q = quote(c)
        problems = list(q.problems)
        if not customer.strip():
            problems.append("Name the customer.")
        if q.approval_chain and len(justification.strip()) < 15:
            problems.append(f"Write why this deal needs {q.approver} approval (a sentence or two).")
        summary = ("Not ready: " + " ".join(problems) if problems else
                   f"Approval request for {customer.strip()}: {q.acv} a year, {q.tcv} over {q.term_years} "
                   f"year{'s' if q.term_years > 1 else ''}, {q.effective_discount_pct}% off list, margin {q.margin_pct}%. "
                   + (f"Goes to {', then '.join(q.approval_chain)}." if q.approval_chain else
                      "Within your own authority; no approval needed.") + " This is a draft; nothing has been sent.")
        return ApprovalDraft(ok=not problems, problems=problems, approvers=q.approval_chain, summary=summary)

    @srv.resource(UI_URI, mime_type="text/html;profile=mcp-app",
                  description="Deal pricing with sliders that re-price live and an approval draft (MCP App).")
    def quote_app() -> str:
        return APP_HTML.read_text(encoding="utf-8")

    return srv


if __name__ == "__main__":
    build_server().run()
