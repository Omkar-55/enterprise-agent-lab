"""The same shipment as an A2UI surface, drawn with the host's own components.

Input: the `structuredContent` that the MCP tool returned. Output: A2UI v1.0
messages. Compare with `tracker_app.html`: the data and the actions are the
same, but here the host decides how things look.
"""

from __future__ import annotations

from a2ui_kit import builder as b

from shipments import fmt_day


def shipment_surface(sid: str, s: dict, notice: str = "") -> list[dict]:
    exc = s["status"] == "exception"
    body = ["hdr", "sub", "alert", "events", "notice"]
    comps = [
        b.card("root", "body"),
        b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
        b.text("title", f"## {s['item']}"),
        b.status_badge("badge", s["status_label"], tone="attention" if exc else "positive"),
        b.text("sub", f"{s['awb']} · from {s['merchant']} · to {s['consignee']}, {s['city']}", variant="caption"),
        b.text("alert", f"⚠️ {s['exception']} · attempt {s['attempts']} of {s['max_attempts']}" if s["exception"] else ""),
        b.data_table("events", [{"key": "what", "label": "Event"}, {"key": "where", "label": "Where"},
                                {"key": "at", "label": "When"}], b.path("/events")),
        b.text("notice", notice),
    ]
    data: dict = {"events": list(reversed(s["events"])),
                  "fix": {"day": [s["dates"][0]] if s["dates"] else [], "slot": ["morning"], "note": "",
                          "point": [s["pickup_points"][0]["id"]] if s["pickup_points"] else []}}
    if s["can_reschedule"]:
        body += ["fix_card"]
        fix_children = ["fix_title", "f_day", "f_slot"] + (["f_note"] if s["needs_address_fix"] else []) + ["f_actions"]
        reschedule_checks = [b.required_check("/fix/day", "Pick a day."), b.required_check("/fix/slot", "Pick a slot.")]
        if s["needs_address_fix"]:
            reschedule_checks.append(b.required_check("/fix/note", "Add the missing address detail."))
        comps += [
            b.card("fix_card", "fix_body"),
            b.column("fix_body", fix_children + (["pp_title", "f_point", "pp_actions"] if s["pickup_points"] else [])),
            b.text("fix_title", "### Pick a new delivery time"),
            b.choice("f_day", "Day", "/fix/day", [(d, fmt_day(d)) for d in s["dates"]], chips=True),
            b.choice("f_slot", "Slot", "/fix/slot", [(o["id"], o["label"]) for o in s["slots"]], chips=True),
            b.row("f_actions", ["resched"], justify="end"),
            *b.labelled_button("resched", "Reschedule", "reschedule", variant="primary", checks=reschedule_checks,
                               context={"fix": b.path("/fix")}, user_message="Rescheduled the delivery"),
        ]
        if s["needs_address_fix"]:
            comps.append(b.text_field("f_note", "Missing address detail", "/fix/note", placeholder="Flat 402, Tower B"))
        if s["pickup_points"]:
            comps += [
                b.text("pp_title", "### Or collect it nearby"),
                b.choice("f_point", "Pickup point", "/fix/point", [(o["id"], o["label"]) for o in s["pickup_points"]]),
                b.row("pp_actions", ["redirect"], justify="end"),
                *b.labelled_button("redirect", "Send to pickup point", "redirect",
                                   context={"fix": b.path("/fix")}, user_message="Sent it to a pickup point"),
            ]
    else:
        body += ["done"]
        comps.append(b.text("done", f"Promised by {fmt_day(s['promised'])}. Nothing to do.", variant="caption"))
    comps.insert(1, b.column("body", body))
    return [b.create_surface(sid, comps, data)]
