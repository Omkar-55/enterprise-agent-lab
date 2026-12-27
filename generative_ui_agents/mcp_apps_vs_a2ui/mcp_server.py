"""Delivery desk MCP server with an MCP App (SEP-1865, `ui://` resources).

Tools:
  get_shipment(awb)                       -> structured shipment, rendered by the MCP App
  reschedule_delivery(awb, day, slot, address_note)
  redirect_to_pickup(awb, point_id)

`get_shipment` declares `_meta.ui.resourceUri`, so an MCP Apps host shows the
HTML in `tracker_app.html` in a sandboxed iframe. Hosts without MCP Apps
support still get the JSON result as text.

Run standalone over stdio (for any MCP host):  python mcp_server.py
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from shipments import ShipmentError, Store

UI_URI = "ui://delivery-desk/tracker"
APP_HTML = Path(__file__).with_name("tracker_app.html")


class Event(BaseModel):
    at: str
    where: str
    what: str


class Option(BaseModel):
    id: str
    label: str


class Shipment(BaseModel):
    awb: str
    merchant: str
    item: str
    consignee: str
    city: str
    cod_amount: int
    status: str
    status_label: str
    exception: str
    attempts: int
    max_attempts: int
    promised: str
    events: list[Event]
    can_reschedule: bool
    needs_address_fix: bool
    dates: list[str]
    slots: list[Option]
    pickup_points: list[Option]


class ChangeResult(BaseModel):
    ok: bool
    message: str
    awb: str


def build_server(store: Store | None = None) -> MCPServer:
    store = store or Store()
    srv = MCPServer("delivery-desk", instructions="Track parcels and fix failed deliveries.")

    @srv.tool(meta={"ui": {"resourceUri": UI_URI, "visibility": ["model", "app"]}})
    def get_shipment(awb: str) -> Shipment:
        """Look up a parcel by its air waybill (AWB) number, with tracking events and delivery options."""
        try:
            return Shipment(**store.view(awb))
        except ShipmentError as exc:
            raise ToolError(str(exc)) from exc

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def reschedule_delivery(awb: str, day: str, slot: str, address_note: str = "") -> ChangeResult:
        """Move the next delivery attempt to another day (YYYY-MM-DD) and slot (morning, afternoon, evening)."""
        try:
            return ChangeResult(**store.reschedule(awb, day, slot, address_note))
        except ShipmentError as exc:
            raise ToolError(str(exc)) from exc

    @srv.tool(meta={"ui": {"visibility": ["model", "app"]}})
    def redirect_to_pickup(awb: str, point_id: str) -> ChangeResult:
        """Send the parcel to a pickup point or locker instead of the home address."""
        try:
            return ChangeResult(**store.redirect(awb, point_id))
        except ShipmentError as exc:
            raise ToolError(str(exc)) from exc

    @srv.resource(UI_URI, mime_type="text/html;profile=mcp-app",
                  description="Shipment tracker and delivery-fix form (MCP App).")
    def tracker_app() -> str:
        return APP_HTML.read_text(encoding="utf-8")

    return srv


if __name__ == "__main__":
    build_server().run()
