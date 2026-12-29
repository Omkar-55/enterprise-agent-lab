"""Access review MCP server with an MCP App: the quarterly access review inside any MCP client.

Tools:
  get_review()                          -> every person's access with a recommendation and its reason (MCP App)
  decide(person, access, decision)      -> keep | revoke | keep_with_control, with the same refusals as the demo
  accept_recommendations()              -> applies the clear keeps and revokes; judgment calls stay open
  certify()                             -> only when complete: revocation tickets (drafts) and an audit summary

`get_review` declares `_meta.ui.resourceUri`, so a client that supports MCP Apps
shows `mcp_app.html` in a sandboxed iframe, with Keep / Revoke / Keep with control
on every row. The review lives in this server process; nothing is changed in any
system and nothing is sent.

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

from narrative import facts, rule_summary  # noqa: E402
from review import (CAMPAIGN, DUE, ENTITLEMENTS, REVIEWER, SOD, User, can_certify, decide, ent_label,  # noqa: E402
                    progress, recommend, users)

UI_URI = "ui://access-review/review"
APP_HTML = HERE / "mcp_app.html"
DECISIONS = {"keep": "keep", "revoke": "revoke", "keep_with_control": "keep_control"}


class Grant(BaseModel):
    access: str
    label: str
    last_used: str
    recommendation: str
    why: str
    decision: str
    control: str


class Person(BaseModel):
    id: str
    name: str
    role: str
    status: str
    note: str
    grants: list[Grant]


class Conflict(BaseModel):
    person: str
    pair: str
    risk: str
    state: str


class Review(BaseModel):
    campaign: str
    reviewer: str
    due: str
    decided: int
    total: int
    to_revoke: int
    open_conflicts: int
    certified: bool
    still_to_do: list[str]
    people: list[Person]
    conflicts: list[Conflict]


class Result(BaseModel):
    ok: bool
    message: str
    review: Review


class Certificate(BaseModel):
    ok: bool
    problems: list[str]
    tickets: list[str]
    summary: str


def _review(us: list[User], certified: bool) -> Review:
    p = progress(us)
    people = [Person(id=u.id, name=u.name, role=u.role, status=u.status, note=u.note, grants=[
        Grant(access=g.ent, label=ent_label(g.ent), last_used=g.last_used.isoformat() if g.last_used else "never",
              recommendation=recommend(u, g)[0], why=recommend(u, g)[1],
              decision={"keep_control": "keep_with_control"}.get(g.decision, g.decision), control=g.control)
        for g in u.grants]) for u in us]
    conflicts = []
    for u in us:
        for a, b, risk, _ in SOD:
            ga = next((g for g in u.grants if g.ent == a), None)
            gb = next((g for g in u.grants if g.ent == b), None)
            if ga and gb:
                state = ("revoked" if "revoke" in (ga.decision, gb.decision) else
                         "control recorded" if "keep_control" in (ga.decision, gb.decision) else "open")
                conflicts.append(Conflict(person=u.name, pair=f"{ent_label(a)} + {ent_label(b)}",
                                          risk=f"One person {risk}", state=state))
    return Review(campaign=CAMPAIGN, reviewer=REVIEWER, due=DUE.isoformat(), decided=p["done"], total=p["total"],
                  to_revoke=p["revoke"], open_conflicts=p["sod_open"], certified=certified,
                  still_to_do=[] if certified else can_certify(us), people=people, conflicts=conflicts)


def build_server(people: list[User] | None = None) -> MCPServer:
    us = people if people is not None else users()
    state = {"certified": False}
    srv = MCPServer("access-review", instructions="Quarterly user access review for finance systems. Recommend, "
                                                  "but let the reviewer decide; nothing is changed or sent.")

    def locked():
        if state["certified"]:
            raise ToolError("This review is certified and locked.")

    @srv.tool(meta={"ui": {"resourceUri": UI_URI, "visibility": ["model", "app"]}})
    def get_review() -> Review:
        """The current access review: each person's access, the recommendation with its reason, decisions so far,
        segregation-of-duties conflicts, and what's left before it can be certified."""
        return _review(us, state["certified"])

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def decide_access(person: str, access: str, decision: str) -> Result:
        """Record the reviewer's decision on one access item: keep, revoke or keep_with_control. Keeping both
        sides of a conflict needs keep_with_control (a documented compensating control); a leaver's access can
        only be revoked."""
        locked()
        u = next((x for x in us if x.id == person), None)
        if u is None:
            raise ToolError(f"No one called '{person}' in this review. People: {', '.join(x.id for x in us)}.")
        if decision not in DECISIONS:
            raise ToolError("Decision must be keep, revoke or keep_with_control.")
        if access not in ENTITLEMENTS:
            raise ToolError(f"Unknown access '{access}'.")
        refusal = decide(u, access, DECISIONS[decision])
        if refusal:
            return Result(ok=False, message=refusal, review=_review(us, False))
        return Result(ok=True, message=f"{u.name}: {ent_label(access)}, {decision.replace('_', ' ')}.",
                      review=_review(us, False))

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def accept_recommendations() -> Result:
        """Apply the clear recommendations (revokes first, then keeps). Items that are the reviewer's call stay open."""
        locked()
        n = 0
        for u in us:
            for g in u.grants:
                if not g.decision and recommend(u, g)[0] == "revoke" and not decide(u, g.ent, "revoke"):
                    n += 1
        for u in us:
            for g in u.grants:
                if not g.decision and recommend(u, g)[0] == "keep" and not decide(u, g.ent, "keep"):
                    n += 1
        left = sum(1 for u in us for g in u.grants if not g.decision)
        return Result(ok=True, message=f"Applied {n} recommendations; {left} left for you to decide.",
                      review=_review(us, False))

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def certify() -> Certificate:
        """Certify the review. Refused until every item is decided and every conflict is revoked or controlled.
        Revocation tickets and the summary are drafts; nothing is sent."""
        locked()
        problems = can_certify(us)
        if problems:
            return Certificate(ok=False, problems=problems, tickets=[], summary="")
        state["certified"] = True
        tickets = [f"IAM-{8800 + i}: remove {ent_label(g.ent)} from {u.name}" for i, (u, g) in
                   enumerate(((u, g) for u in us for g in u.grants if g.decision == "revoke"), 1)]
        return Certificate(ok=True, problems=[], tickets=tickets, summary=rule_summary(facts(us)))

    @srv.resource(UI_URI, mime_type="text/html;profile=mcp-app",
                  description="Access review with keep, revoke and keep-with-control on every row (MCP App).")
    def review_app() -> str:
        return APP_HTML.read_text(encoding="utf-8")

    return srv


if __name__ == "__main__":
    build_server().run()
