"""Host app: one MCP server, two ways to show its UI.

  Left pane  - MCP Apps: the server's own HTML (ui:// resource) in a sandboxed
               iframe; this host relays JSON-RPC between the iframe and the server.
  Right pane - A2UI: this host turns the same tool result into A2UI JSON and
               draws it with its own components.

Run: uvicorn app:app --port 8105   (from this folder)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anyio  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from mcp import Client  # noqa: E402

load_dotenv(HERE / ".env")

from a2ui_kit.llm import LLM  # noqa: E402
from a2ui_kit.server import Session, Turn, create_app  # noqa: E402
from a2ui_adapter import shipment_surface  # noqa: E402
from mcp_server import UI_URI, build_server  # noqa: E402

MCP = build_server()  # in-process MCP server; the host talks to it with a real MCP client

# Restrictive default CSP from the MCP Apps spec (no network, no external scripts).
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data:; media-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'")


async def mcp_call(name: str, arguments: dict) -> dict:
    async with Client(MCP) as client:
        result = await client.call_tool(name, arguments)
    return result.model_dump(by_alias=True, exclude_none=True, mode="json")


def tool_error(result: dict) -> str | None:
    if not result.get("isError"):
        return None
    text = (result.get("content") or [{}])[0].get("text", "Tool failed")
    return re.sub(r"^Error executing tool \w+: ", "", text)


class DeliveryDeskAgent:
    """A2UI side: same MCP tools, host-drawn UI."""

    title = "MCP Apps vs A2UI: delivery desk"
    greeting = "Enter an AWB number, or pick an example. Both panes call the same MCP server."

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        if action:
            act = action["action"]
            if act.get("surfaceId") != st.get("surface"):
                return Turn(reply="That card is out of date.")
            fix = (act.get("context") or {}).get("fix") or {}
            first = lambda v: (v[0] if v else "") if isinstance(v, list) else (v or "")  # noqa: E731
            if act.get("name") == "reschedule":
                tool, args = "reschedule_delivery", {"awb": st["awb"], "day": first(fix.get("day")),
                                                     "slot": first(fix.get("slot")), "address_note": fix.get("note", "")}
            elif act.get("name") == "redirect":
                tool, args = "redirect_to_pickup", {"awb": st["awb"], "point_id": first(fix.get("point"))}
            else:
                return Turn(reply=f"Unknown action {act.get('name')}")
            result = anyio.run(mcp_call, tool, args)
            if err := tool_error(result):
                return Turn(reply=err)
            return self._show(session, st["awb"], result["structuredContent"]["message"])
        m = re.search(r"AWB\s?\d{10}", (message or "").upper())
        if not m:
            return Turn(reply="I need an AWB number like AWB7781200341.")
        return self._show(session, m.group(0).replace(" ", ""), "")

    def _show(self, session: Session, awb: str, notice: str) -> Turn:
        result = anyio.run(mcp_call, "get_shipment", {"awb": awb})
        if err := tool_error(result):
            return Turn(reply=err)
        old = session.state.get("surface")
        sid = session.new_surface_id("a2ui")
        session.state.update(surface=sid, awb=awb)
        msgs = ([{"version": "1.0", "deleteSurface": {"surfaceId": old}}] if old else []) + \
            shipment_surface(sid, result["structuredContent"], notice)
        return Turn(reply=notice or f"{awb}: {result['structuredContent']['status_label']}.", messages=msgs,
                    notes=[f"A2UI payload: {len(json.dumps(msgs, ensure_ascii=False).encode())} bytes"])


app = create_app(DeliveryDeskAgent(), HERE / "static")


@app.get("/host.js")
def host_js() -> FileResponse:
    return FileResponse(HERE / "static" / "host.js", media_type="text/javascript")


class OpenRequest(BaseModel):
    awb: str


class CallRequest(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


@app.post("/api/mcp/open")
async def mcp_open(req: OpenRequest) -> dict:
    """What an MCP Apps host does: find the tool's UI, fetch it, call the tool."""
    async with Client(MCP) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        uri = ((tools["get_shipment"].meta or {}).get("ui") or {}).get("resourceUri") or UI_URI
        res = (await client.read_resource(uri)).contents[0]
        result = (await client.call_tool("get_shipment", {"awb": req.awb})).model_dump(
            by_alias=True, exclude_none=True, mode="json")
    html = res.text.replace("<head>", f'<head>\n<meta http-equiv="Content-Security-Policy" content="{CSP}">', 1)
    return {"tool": "get_shipment", "arguments": {"awb": req.awb}, "resourceUri": uri, "mimeType": res.mime_type,
            "html": html, "htmlBytes": len(res.text.encode()), "result": result, "error": tool_error(result)}


@app.post("/api/mcp/call")
async def mcp_proxy(req: CallRequest) -> dict:
    """Relay a tools/call from the iframe. Only tools the server marks visible to apps."""
    async with Client(MCP) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        tool = tools.get(req.name)
        visibility = (((tool.meta or {}).get("ui") or {}).get("visibility") or ["model", "app"]) if tool else []
        result = (await client.call_tool(req.name, req.arguments)).model_dump(
            by_alias=True, exclude_none=True, mode="json") if "app" in visibility else None
    if result is None:
        raise HTTPException(403, f"Tool {req.name} is not available to apps")
    return result
