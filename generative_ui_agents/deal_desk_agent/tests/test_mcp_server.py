"""Protocol-level tests for the deal-desk MCP server: in process, and over stdio as a client would run it."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anyio  # noqa: E402

from mcp import Client, StdioServerParameters  # noqa: E402
from mcp_server import UI_URI, build_server  # noqa: E402

DEAL = {"sites": 6, "users": 180, "addons": ["analytics", "premium_support"]}


async def _session(client):
    out = {"tools": {t.name: t for t in (await client.list_tools()).tools},
           "resources": {str(r.uri) for r in (await client.list_resources()).resources},
           "ui": (await client.read_resource(UI_URI)).contents[0]}
    calls = {
        "list": ("price_deal", DEAL),
        "d15": ("price_deal", {**DEAL, "discount_pct": 15}),
        "d25": ("price_deal", {**DEAL, "discount_pct": 25}),
        "d35": ("price_deal", {**DEAL, "discount_pct": 35}),
        "bad_addon": ("price_deal", {**DEAL, "addons": ["blockchain"]}),
        "bad_disc": ("price_deal", {**DEAL, "discount_pct": 70}),
        "svc": ("price_deal", {**DEAL, "services_discount_pct": 20}),
        "opts": ("structure_options", {**DEAL, "target_pct": 25}),
        "sub_no_reason": ("submit_for_approval", {**DEAL, "discount_pct": 25, "customer": "Northwind Foods"}),
        "sub_ok": ("submit_for_approval", {**DEAL, "discount_pct": 25, "customer": "Northwind Foods",
                                           "justification": "Competing quote from Stackly at 22% below our list price."}),
        "sub_small": ("submit_for_approval", {**DEAL, "discount_pct": 5, "customer": "Northwind Foods"}),
    }
    for k, (name, args) in calls.items():
        out[k] = await client.call_tool(name, args)
    return out


def _check(o):
    assert set(o["tools"]) == {"price_deal", "structure_options", "submit_for_approval"}
    assert o["tools"]["price_deal"].meta["ui"]["resourceUri"] == UI_URI and o["tools"]["price_deal"].output_schema
    assert UI_URI in o["resources"]
    ui = o["ui"]
    assert ui.mime_type == "text/html;profile=mcp-app" and "ui/initialize" in ui.text and "tools/call" in ui.text
    assert "<script src" not in ui.text and "fetch(" not in ui.text
    s = lambda k: o[k].structured_content  # noqa: E731
    assert s("list")["approver"] == "Account executive" and s("list")["approval_chain"] == []
    assert s("d15")["approval_chain"] == ["Sales manager"]
    assert s("d25")["approval_chain"] == ["Sales manager", "VP sales"]
    assert s("d35")["approver"] == "CFO" and s("d35")["below_floor"] is True  # margin under 60%
    assert s("d35")["margin_pct"] < 60 < s("d25")["margin_pct"]
    assert o["bad_addon"].is_error and "Unknown add-on" in o["bad_addon"].content[0].text
    assert o["bad_disc"].is_error and "between 0 and 50" in o["bad_disc"].content[0].text
    assert any("10%" in p for p in s("svc")["problems"])
    opts = s("opts")
    assert opts["current_approver"] == "Account executive" and opts["options"]
    assert opts["options"][0]["effective_discount_pct"] >= 25
    order = ["Account executive", "Sales manager", "VP sales", "CFO"]
    assert [order.index(x["approver"]) for x in opts["options"]] == sorted(order.index(x["approver"]) for x in opts["options"])
    assert opts["options"][0]["approver"] != "VP sales"  # a 3-year term reaches 25% with less approval than a flat 25%
    assert not s("sub_no_reason")["ok"] and "VP sales approval" in s("sub_no_reason")["problems"][0]
    ok = s("sub_ok")
    assert ok["ok"] and ok["approvers"] == ["Sales manager", "VP sales"] and "nothing has been sent" in ok["summary"]
    assert s("sub_small")["ok"] and "Within your own authority" in s("sub_small")["summary"]


def test_tools_ui_resource_and_calls_in_process():
    async def go():
        async with Client(build_server()) as c:
            return await _session(c)
    _check(anyio.run(go))


def test_same_over_stdio_like_a_desktop_client():
    params = StdioServerParameters(command=sys.executable, args=[str(HERE / "mcp_server.py")], cwd=str(HERE))

    async def go():
        async with Client(params) as c:
            return await _session(c)
    _check(anyio.run(go))
