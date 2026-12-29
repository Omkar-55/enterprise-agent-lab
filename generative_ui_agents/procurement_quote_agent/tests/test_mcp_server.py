"""Protocol-level tests for the quote-desk MCP server: in process, and over stdio as a client would run it."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anyio  # noqa: E402

from mcp import Client, StdioServerParameters  # noqa: E402
from mcp_server import UI_URI, build_server  # noqa: E402


async def _session(client):
    tools = {t.name: t for t in (await client.list_tools()).tools}
    resources = {str(r.uri): r for r in (await client.list_resources()).resources}
    ui = (await client.read_resource(UI_URI)).contents[0]
    top = await client.call_tool("compare_quotes", {})
    price_only = await client.call_tool("compare_quotes", {"price": 100, "delivery": 0, "warranty": 0, "rating": 0})
    bad = await client.call_tool("compare_quotes", {"price": 0, "delivery": 0, "warranty": 0, "rating": 0})
    quote = await client.call_tool("read_quote", {"vendor": "orbit"})
    award_top = await client.call_tool("prepare_award", {"vendor": "nimbus"})
    award_other = await client.call_tool("prepare_award", {"vendor": "lumen"})
    award_bad = await client.call_tool("prepare_award", {"vendor": "vertex", "justification": "x" * 40})
    return tools, resources, ui, top, price_only, bad, quote, award_top, award_other, award_bad


def _check(tools, resources, ui, top, price_only, bad, quote, award_top, award_other, award_bad):
    assert set(tools) == {"compare_quotes", "read_quote", "prepare_award"}
    assert tools["compare_quotes"].meta["ui"]["resourceUri"] == UI_URI and tools["compare_quotes"].output_schema
    assert UI_URI in resources
    assert ui.mime_type == "text/html;profile=mcp-app"
    assert "ui/initialize" in ui.text and "tools/call" in ui.text
    assert "<script src" not in ui.text and "fetch(" not in ui.text  # nothing external under the default CSP
    c = top.structured_content
    assert c["recommended"] == "nimbus" and c["rows"][0]["name"] == "Nimbus Systems"
    assert [r["compliant"] for r in c["rows"]][-2:] == [False, False]  # Vertex and Keystone fail the RFQ
    assert price_only.structured_content["rows"][0]["rank"] == 1
    assert bad.is_error and "at least one above zero" in bad.content[0].text
    assert "Orbit" in quote.structured_content["name"] and quote.structured_content["read"]["total_price"]
    assert award_top.structured_content["ok"] and "Department head" in award_top.structured_content["approvers"]
    assert not award_other.structured_content["ok"]                       # not the top pick, no justification
    assert any("justification" in p for p in award_other.structured_content["problems"])
    assert any("doesn't meet the RFQ" in p for p in award_bad.structured_content["problems"])


def test_tools_ui_resource_and_calls_in_process():
    async def go():
        async with Client(build_server()) as c:
            return await _session(c)
    _check(*anyio.run(go))


def test_same_over_stdio_like_a_desktop_client():
    params = StdioServerParameters(command=sys.executable, args=[str(HERE / "mcp_server.py")], cwd=str(HERE))

    async def go():
        async with Client(params) as c:
            return await _session(c)
    _check(*anyio.run(go))
