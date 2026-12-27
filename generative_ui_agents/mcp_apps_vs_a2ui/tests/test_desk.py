"""Both paths through one MCP server: the MCP Apps host endpoints and the A2UI agent."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anyio  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from mcp import Client  # noqa: E402

import app as host  # noqa: E402
from mcp_server import UI_URI, build_server  # noqa: E402
from shipments import Store, delivery_dates  # noqa: E402


def fresh():
    host.MCP = build_server(Store())  # reset shipment state between tests
    return TestClient(host.app)


def test_mcp_server_declares_ui_and_serves_mcp_app_resource():
    async def go():
        async with Client(build_server(Store())) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            res = (await c.read_resource(UI_URI)).contents[0]
            return tools, res
    tools, res = anyio.run(go)
    assert tools["get_shipment"].meta["ui"]["resourceUri"] == UI_URI
    assert tools["get_shipment"].output_schema  # structured output for both UIs
    assert res.mime_type == "text/html;profile=mcp-app"
    assert "ui/initialize" in res.text and "<script src" not in res.text  # no external scripts under the default CSP


def test_no_sunday_deliveries():
    assert all(d.weekday() != 6 for d in delivery_dates(10))


def test_mcp_app_host_open_and_relay():
    c = fresh()
    d = c.post("/api/mcp/open", json={"awb": "AWB7781200341"}).json()
    assert d["mimeType"] == "text/html;profile=mcp-app"
    assert "Content-Security-Policy" in d["html"] and "connect-src 'none'" in d["html"]
    assert d["result"]["structuredContent"]["can_reschedule"] is True
    day = d["result"]["structuredContent"]["dates"][0]
    r = c.post("/api/mcp/call", json={"name": "reschedule_delivery",
                                      "arguments": {"awb": "AWB7781200341", "day": day, "slot": "evening"}}).json()
    assert r["structuredContent"]["ok"] is True
    # The change is visible to the other UI too: same server, same state.
    t = c.post("/api/turn", json={"sessionId": "x", "message": "where is AWB7781200341"}).json()
    assert "Rescheduled" in t["reply"]


def test_a2ui_path_rules_and_errors():
    c = fresh()
    t = c.post("/api/turn", json={"sessionId": "y", "message": "AWB7781200977"}).json()
    surface = next(m["createSurface"] for m in t["messages"] if "createSurface" in m)
    ids = {x["id"] for x in surface["components"]}
    assert {"f_day", "f_slot", "f_note", "f_point"} <= ids  # address exception shows the note field
    act = {"version": "1.0", "action": {"name": "redirect", "surfaceId": surface["surfaceId"], "sourceComponentId": "r",
                                        "timestamp": "t", "context": {"fix": surface["dataModel"]["fix"]}}}
    assert "Cash-on-delivery" in c.post("/api/turn", json={"sessionId": "y", "action": act}).json()["reply"]
    act["action"].update(name="reschedule", context={"fix": {**surface["dataModel"]["fix"], "note": "Flat 402"}})
    done = c.post("/api/turn", json={"sessionId": "y", "action": act}).json()
    assert done["reply"].startswith("Delivery moved to")
    comps = next(m["createSurface"] for m in done["messages"] if "createSurface" in m)["components"]
    assert next(x for x in comps if x["id"] == "badge")["label"] == "Rescheduled"


def test_unknown_awb_and_tool_visibility():
    c = fresh()
    assert "No shipment" in c.post("/api/mcp/open", json={"awb": "AWB0000000000"}).json()["error"]
    assert "AWB number" in c.post("/api/turn", json={"sessionId": "z", "message": "hello"}).json()["reply"]
    assert c.post("/api/mcp/call", json={"name": "delete_everything", "arguments": {}}).status_code == 403
