"""Corporate travel request: options priced against policy, exceptions explained, approvals worked out.

    "Mumbai 12-14 Jan for a client workshop, morning flights"
        ─► trip surface: outbound, return and hotel options, each marked
           in policy, needs a reason, or blocked, with the rule that decided it
    Choose (per option) ─► totals, policy status and approvers update in place
    Review & submit ─► one reason covers every flagged item; the server
           re-checks everything and refuses blocked or unexplained items
    Submit ─► request id and approver chain (demo: nothing is sent or booked)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from intake import llm_request, rule_request
from policy import (CITIES, EMPLOYEES, HOME, HOTELS, TODAY, Trip, allowed_cabin, approvers, band, can_submit, check_flight,
                    check_hotel, costs, flights, inr, lines, nights)

LABEL = {"ok": "✅ In policy", "reason": "✍️ Needs a reason", "blocked": "⛔ Blocked", "missing": "○ Not chosen"}


def dd(x) -> str:
    return x.strftime("%a %d %b")


class TravelRequestAgent:
    title = "Travel request agent (A2UI)"
    greeting = ("Where, when and why? For example *\"Mumbai 12-14 Jan for a client workshop, morning flights\"*. "
                "I'll show flights and hotels checked against travel policy, explain any exception, and work out who "
                "approves. Nothing is booked.")

    def __init__(self, today=TODAY):
        self.today = today

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That trip screen is out of date.")
            trip: Trip = st["trip"]
            form = (data_model or {}).get("form") or {}
            trip.reason = str(form.get("reason", trip.reason))[:500]
            trip.purpose = str(form.get("purpose", trip.purpose))[:120]
            if trip.submitted:
                return Turn(reply=f"Request {trip.submitted} is already with the approvers. Start a new request to "
                                  "change it.")
            ctx = act.get("context") or {}
            name = act.get("name")
            if name == "choose":
                return self._choose(session, str(ctx.get("leg") or ""), str(ctx.get("id") or ""))
            if name == "submit":
                return self._submit(session)
            return Turn(reply=f"I don't know how to handle '{name}'.")
        text = message or ""
        notes: list[str] = []
        if llm.is_mock:
            r = rule_request(text, self.today)
        else:
            try:
                r = llm_request(llm, text, self.today)
            except LLMError as exc:
                notes.append(f"Model failed, used rules instead: {exc}")
                r = rule_request(text, self.today)
        missing = [w for w, v in (("destination", r.city), ("dates", r.out)) if not v]
        if missing:
            return Turn(reply=f"I need the {' and '.join(missing)}. Cities in the travel policy: "
                              + ", ".join(CITIES) + ".", notes=notes)
        if r.out <= self.today:
            return Turn(reply="The trip has to start after today.", notes=notes)
        if r.back < r.out:
            return Turn(reply="The return date is before the outbound date.", notes=notes)
        trip = Trip(r.traveller, r.city, r.out, r.back, r.purpose, r.prefer)
        return self._open(session, trip, notes)

    # ------------------------------------------------------------ data
    def _options(self, trip: Trip, leg: str) -> list[dict]:
        opts = flights(trip, leg)
        chosen = trip.flight_out if leg == "out" else trip.flight_back
        early = trip.prefer != "evening"
        opts = sorted(opts, key=lambda f: (f.depart if early else str(2400 - int(f.depart.replace(":", "")))))
        cards = []
        for f in opts:
            c = check_flight(trip, f, opts)
            cards.append({"leg": leg, "id": f.id,
                          "head": f"**{f.depart} → {f.arrive}** · {f.carrier} · "
                                  f"{'nonstop' if not f.stops else f'{f.stops} stop'} · {f.cabin}",
                          "sub": f"{inr(f.fare)} · {'refundable' if f.refundable else 'non-refundable'} · {c['why']}",
                          "state": "★ Chosen" if f.id == chosen else LABEL[c["status"]]})
        return cards

    def _hotels(self, trip: Trip) -> list[dict]:
        out = []
        for name, rate, km in HOTELS[trip.city]:
            c = check_hotel(trip, rate)
            out.append({"leg": "hotel", "id": name,
                        "head": f"**{name}** · {km:g} km from the office",
                        "sub": f"{inr(rate)} a night · {inr(rate * nights(trip))} for {nights(trip)} night"
                               f"{'s' if nights(trip) != 1 else ''} · {c['why']}",
                        "state": "★ Chosen" if name == trip.hotel else LABEL[c["status"]]})
        return out

    def _data(self, st: dict) -> dict:
        trip: Trip = st["trip"]
        e = EMPLOYEES[trip.traveller]
        cs = costs(trip)
        ls = lines(trip)
        flagged = [l for l in ls if l["status"] == "reason"]
        blocked = [l for l in ls if l["status"] == "blocked"]
        problems = can_submit(trip)
        chain = approvers(trip)
        if trip.submitted:
            status, headline = "Submitted", (f"Request {trip.submitted} is waiting for {chain[0]['who']}. "
                                             "Demo: nothing was sent and nothing is booked.")
        elif blocked:
            status, headline = "Blocked", "Something chosen isn't bookable: " + "; ".join(
                f"{l['label'].lower()}, {l['why']}" for l in blocked)
        elif problems:
            status = "Draft"
            headline = ("Still to do: " + " ".join(problems))
        else:
            status, headline = "Ready", "Ready to submit" + (f", with {len(flagged)} exception{'s' if len(flagged) > 1 else ''} explained." if
                                                             flagged else ", everything in policy.")
        return {
            "kpi": {"total": inr(sum(cs.values())), "policy": "Blocked" if blocked else
                    (f"{len(flagged)} exception{'s' if len(flagged) > 1 else ''}" if flagged else "In policy"),
                    "approvers": str(len(chain)), "cabin": allowed_cabin(trip.traveller, trip.city).title()},
            "status": status, "headline": headline,
            "out": self._options(trip, "out"), "back": self._options(trip, "back"), "hotels": self._hotels(trip),
            "lines": [{"label": l["label"], "state": LABEL[l["status"]], "why": l["why"]} for l in ls]
                     + [{"label": "Flights", "state": "", "why": inr(cs["flights"])},
                        {"label": "Hotel", "state": "", "why": inr(cs["hotel"])},
                        {"label": f"Per diem ({nights(trip) + 1} days)", "state": "", "why": inr(cs["diem"])}],
            "chain": chain,
            "form": {"reason": trip.reason, "purpose": trip.purpose},
            "who": f"{e['name']} · {e['grade']} · {e['team']}",
        }

    def _open(self, session: Session, trip: Trip, notes: list[str]) -> Turn:
        st = session.state
        st["trip"] = trip
        old, sid = st.get("sid"), session.new_surface_id("trip")
        st["sid"] = sid
        st["live"].discard(old)
        st["live"].add(sid)

        def option_list(lid: str, path: str, prefix: str) -> list[dict]:
            return [
                {"id": lid, "component": "List", "children": {"path": path, "componentId": f"{prefix}_card"}},
                b.card(f"{prefix}_card", f"{prefix}_body"),
                b.row(f"{prefix}_body", [f"{prefix}_txt", f"{prefix}_side"], align="center", justify="spaceBetween"),
                b.column(f"{prefix}_txt", [f"{prefix}_head", f"{prefix}_sub"]),
                b.text(f"{prefix}_head", b.path("head")),
                b.text(f"{prefix}_sub", b.path("sub"), variant="caption"),
                b.row(f"{prefix}_side", [f"{prefix}_state", f"{prefix}_pick"], align="center"),
                b.status_badge(f"{prefix}_state", b.path("state")),
                *b.labelled_button(f"{prefix}_pick", "Choose", "choose", variant="borderless",
                                   context={"leg": b.path("leg"), "id": b.path("id")}, user_message="Chose an option"),
            ]

        stay = [{"title": "Hotel", "child": "hotels"}] if nights(trip) else []
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "who", "kpis", "headline", "tabs"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", f"## {HOME} → {trip.city}, {dd(trip.out)}"
                            + (f" to {dd(trip.back)}" if trip.back != trip.out else ", day trip")),
            b.status_badge("badge", b.path("/status"), tone="attention"),
            b.text("who", b.path("/who"), variant="caption"),
            b.row("kpis", ["k_total", "k_policy", "k_appr", "k_cabin"]),
            b.kpi_tile("k_total", "Estimated total", b.path("/kpi/total")),
            b.kpi_tile("k_policy", "Policy", b.path("/kpi/policy")),
            b.kpi_tile("k_appr", "Approvers", b.path("/kpi/approvers")),
            b.kpi_tile("k_cabin", "Cabin allowed", b.path("/kpi/cabin")),
            b.text("headline", b.path("/headline")),
            {"id": "tabs", "component": "Tabs", "tabs": [
                {"title": "Outbound", "child": "outs"}, {"title": "Return", "child": "backs"}, *stay,
                {"title": "Review and submit", "child": "review"}]},
            *option_list("outs", "/out", "o"),
            *option_list("backs", "/back", "r"),
            *(option_list("hotels", "/hotels", "h") if stay else []),
            b.column("review", ["lines", "purpose", "reason", "chain_t", "chain", "submit_row"]),
            b.data_table("lines", [{"key": "label", "label": "Item"}, {"key": "state", "label": "Policy"},
                                   {"key": "why", "label": "Detail"}], b.path("/lines")),
            b.text_field("purpose", "Purpose", "/form/purpose"),
            b.text_field("reason", "Reason for any exception (your manager sees it next to each one)",
                         "/form/reason", variant="longText"),
            b.text("chain_t", "**Who approves**", variant="caption"),
            b.data_table("chain", [{"key": "role", "label": "Step"}, {"key": "who", "label": "Who"},
                                   {"key": "why", "label": "Why"}], b.path("/chain")),
            b.row("submit_row", ["submit_note", "submit"], align="center", justify="spaceBetween"),
            b.text("submit_note", "Submitting sends nothing in this demo and books nothing.", variant="caption"),
            *b.labelled_button("submit", "Submit for approval", "submit", variant="primary",
                               user_message="Submitted the trip for approval"),
        ]
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, self._data(st))]
        e = EMPLOYEES[trip.traveller]
        notice = lines(trip)[0]
        reply = (f"{e['name']} ({e['grade']}) to {trip.city}, {dd(trip.out)}"
                 + (f" to {dd(trip.back)}" if trip.back != trip.out else "")
                 + f". Policy allows {allowed_cabin(trip.traveller, trip.city)} on this route and "
                 + f"{inr(CITIES[trip.city]['cap'][band(trip.traveller)])} a night for the hotel. "
                 + ("" if notice["status"] == "ok" else notice["why"].replace(" Add a reason.", "; that needs a reason. "))
                 + "Choose the flights" + (" and hotel" if nights(trip) else "") + ".")
        return Turn(reply=reply.replace("  ", " "), messages=msgs, notes=notes)

    def _choose(self, session: Session, leg: str, oid: str) -> Turn:
        st = session.state
        trip: Trip = st["trip"]
        if leg in ("out", "back"):
            opts = flights(trip, leg)
            f = next((x for x in opts if x.id == oid), None)
            if f is None:
                return Turn(reply="That flight isn't one of the options.")
            c = check_flight(trip, f, opts)
            if c["status"] == "blocked":
                return Turn(reply=f"I can't add that flight: {c['why']}")
            setattr(trip, "flight_out" if leg == "out" else "flight_back", oid)
            what = f"{'Outbound' if leg == 'out' else 'Return'} {f.depart} {f.carrier}, {inr(f.fare)}"
        elif leg == "hotel":
            h = next((x for x in HOTELS[trip.city] if x[0] == oid), None)
            if h is None or not nights(trip):
                return Turn(reply="That hotel isn't one of the options.")
            c = check_hotel(trip, h[1])
            if c["status"] == "blocked":
                return Turn(reply=f"I can't add {h[0]}: {c['why']}")
            trip.hotel = oid
            what = f"{h[0]}, {inr(h[1])} a night"
        else:
            return Turn(reply="I don't know that option.")
        extra = "" if c["status"] == "ok" else " It's outside policy, so it needs a reason on the Review tab."
        return Turn(reply=f"Chose {what}.{extra} Total now {inr(sum(costs(trip).values()))}.",
                    messages=[b.update_data_model(st["sid"], self._data(st))])

    def _submit(self, session: Session) -> Turn:
        st = session.state
        trip: Trip = st["trip"]
        problems = can_submit(trip)
        if problems:
            return Turn(reply="Not yet: " + " ".join(problems),
                        messages=[b.update_data_model(st["sid"], self._data(st))])
        st["seq"] = st.get("seq", 0) + 1
        trip.submitted = f"TR-{2701 + st['seq']}"
        chain = approvers(trip)
        return Turn(reply=f"Submitted {trip.submitted} ({inr(sum(costs(trip).values()))}). It goes to "
                          + " then ".join(f"{c['who']}" for c in chain)
                          + ". Demo: nothing was sent and nothing is booked.",
                    messages=[b.update_data_model(st["sid"], self._data(st))])

