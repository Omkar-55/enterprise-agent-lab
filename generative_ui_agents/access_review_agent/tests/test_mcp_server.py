"""Protocol-level tests for the access-review MCP server: in process, and over stdio as a client would run it."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anyio  # noqa: E402

from mcp import Client, StdioServerParameters  # noqa: E402
from mcp_server import UI_URI, build_server  # noqa: E402


async def _session(c):
    out = {}
    out["tools"] = {t.name: t for t in (await c.list_tools()).tools}
    out["ui"] = (await c.read_resource(UI_URI)).contents[0]
    out["start"] = (await c.call_tool("get_review", {})).structured_content
    out["early"] = (await c.call_tool("certify", {})).structured_content
    out["leaver"] = (await c.call_tool("decide_access", {"person": "sameer", "access": "bi_viewer", "decision": "keep"})).structured_content
    out["bad"] = await c.call_tool("decide_access", {"person": "nobody", "access": "bi_viewer", "decision": "keep"})
    out["accept"] = (await c.call_tool("accept_recommendations", {})).structured_content
    out["conflict"] = (await c.call_tool("decide_access", {"person": "ishaan", "access": "treasury_release", "decision": "keep"})).structured_content
    await c.call_tool("decide_access", {"person": "ishaan", "access": "treasury_release", "decision": "keep_with_control"})
    await c.call_tool("decide_access", {"person": "ishaan", "access": "erp_ap_clerk", "decision": "keep"})
    out["cert"] = (await c.call_tool("certify", {})).structured_content
    out["locked"] = await c.call_tool("decide_access", {"person": "kiran", "access": "bi_viewer", "decision": "revoke"})
    return out


def _check(o):
    assert set(o["tools"]) == {"get_review", "decide_access", "accept_recommendations", "certify"}
    assert o["tools"]["get_review"].meta["ui"]["resourceUri"] == UI_URI and o["tools"]["get_review"].output_schema
    assert o["ui"].mime_type == "text/html;profile=mcp-app" and "ui/initialize" in o["ui"].text
    assert "<script src" not in o["ui"].text and "fetch(" not in o["ui"].text
    assert o["start"]["total"] == 27 and o["start"]["open_conflicts"] == 5
    assert not o["early"]["ok"] and o["early"]["problems"]
    assert not o["leaver"]["ok"] and "can only be revoked" in o["leaver"]["message"]
    assert o["bad"].is_error
    assert "Applied 25" in o["accept"]["message"] and o["accept"]["review"]["open_conflicts"] == 1
    assert not o["conflict"]["ok"] and "Keep with control" in o["conflict"]["message"]
    assert o["cert"]["ok"] and len(o["cert"]["tickets"]) == 8 and "Neha Kapoor certified" in o["cert"]["summary"]
    assert o["locked"].is_error and "locked" in o["locked"].content[0].text


def test_review_flow_in_process():
    async def go():
        async with Client(build_server()) as c:
            return await _session(c)
    _check(anyio.run(go))


def test_review_flow_over_stdio_like_a_desktop_client():
    params = StdioServerParameters(command=sys.executable, args=[str(HERE / "mcp_server.py")], cwd=str(HERE))

    async def go():
        async with Client(params) as c:
            return await _session(c)
    _check(anyio.run(go))
