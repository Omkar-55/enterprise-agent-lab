"""Contract review against a playbook, as one card per clause.

    "review the contract" ─► each clause is read (model with evidence quotes, or
                             rules), graded green / amber / red against the
                             playbook, and shown with the suggested redline
    per-clause decision   ─► accept, propose the redline, or escalate to legal.
                             The server refuses to accept a red clause without
                             legal, and asks for a note to accept an amber one
    Build negotiation pack ─► redlines in priority order, escalations, accepted
                             points with notes, and a cover note to the vendor
                             (a draft; nothing is sent)
"""

from __future__ import annotations

from a2ui_kit import builder as b
from a2ui_kit.llm import LLM, LLMError
from a2ui_kit.server import Session, Turn

from extract import llm_params, rule_params
from playbook import CLAUSES, CONTRACT_TITLE, PRIORITY, grade

BADGE = {"green": "🟢 Within playbook", "amber": "🟠 Acceptable fallback", "red": "🔴 Outside playbook",
         "unknown": "⚪ Couldn't read"}
DEFAULT_DECISION = {"green": "accept", "amber": "redline", "red": "redline", "unknown": "escalate"}
PRIORITY_ORDER = ["Must have", "Important", "Trade-able"]


class ContractReviewAgent:
    title = "Contract review agent (A2UI)"
    greeting = (
        f"I've got the vendor's paper: **{CONTRACT_TITLE}**. Say *\"review the contract\"* and I'll check every "
        "clause against your buying playbook. This is a demo of a review workflow, not legal advice."
    )

    def handle(self, session: Session, llm: LLM, message: str | None, action: dict | None,
               data_model: dict | None) -> Turn:
        st = session.state
        st.setdefault("live", set())
        if action:
            act = action["action"]
            if act.get("surfaceId") not in st["live"]:
                return Turn(reply="That review is out of date.")
            if act.get("name") == "build_pack":
                return self._pack(session, (act.get("context") or {}).get("clauses") or [])
            return Turn(reply=f"I don't know how to handle '{act.get('name')}'.")
        return self._review(session, llm)

    def _review(self, session: Session, llm: LLM) -> Turn:
        st = session.state
        notes: list[str] = []
        cards, findings = [], {}
        for cid, heading, text in CLAUSES:
            source = "rules"
            if llm.is_mock:
                params = rule_params(cid, text)
            else:
                try:
                    params, dropped = llm_params(llm, cid, text)
                    source = "model, with evidence quotes"
                    if dropped:
                        notes.append(f"{heading}: dropped {', '.join(dropped)} (evidence not found in the clause)")
                        params["_review"] = f"the model's {', '.join(dropped)} had no matching evidence"
                    rules = rule_params(cid, text)
                    if not params.get("_review") and any(params.get(k) != rules.get(k) for k in rules
                                                         if not k.startswith("_") and rules.get(k) is not None):
                        params["_review"] = "the model and the rules read it differently"
                except LLMError as exc:
                    notes.append(f"{heading}: model failed ({exc}); read with rules")
                    params = rule_params(cid, text)
            f = grade(cid, params)
            findings[cid] = f
            cards.append({
                "id": cid, "heading": f"**{heading}** · {PRIORITY.get(cid, '')}",
                "badge": BADGE[f.grade], "grade": f.grade, "finding": f.finding,
                "position": f"Playbook: {f.position}", "text": text,
                "redline": f"Suggested wording: {f.redline}" if f.redline else "No change needed.",
                "source": f"Read by {source}", "decision": [DEFAULT_DECISION[f.grade]], "comment": "",
            })
        st["findings"] = findings
        counts = {g: sum(1 for f in findings.values() if f.grade == g) for g in ("red", "amber", "green")}
        old, sid = st.get("review"), session.new_surface_id("review")
        st["review"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "sub", "kpis", "help", "list", "actions"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Contract review"),
            b.status_badge("badge", "Draft review, not legal advice", tone="attention"),
            b.text("sub", CONTRACT_TITLE, variant="caption"),
            b.row("kpis", ["k_red", "k_amber", "k_green"]),
            b.kpi_tile("k_red", "Outside playbook", b.path("/kpi/red")),
            b.kpi_tile("k_amber", "Fallback positions", b.path("/kpi/amber")),
            b.kpi_tile("k_green", "Within playbook", b.path("/kpi/green")),
            b.text("help", "For each clause choose accept, propose the suggested wording, or escalate to legal. "
                           "Red clauses can't be accepted without legal; accepting an amber one needs a note.",
                   variant="caption"),
            {"id": "list", "component": "List", "children": {"path": "/clauses", "componentId": "c_card"}},
            b.card("c_card", "c_body"),
            b.column("c_body", ["c_head", "c_badge", "c_finding", "c_text", "c_pos", "c_red", "c_src",
                                "c_decision", "c_comment"]),
            b.text("c_head", b.path("heading")),
            b.status_badge("c_badge", b.path("badge")),
            b.text("c_finding", b.path("finding")),
            b.text("c_text", b.fmt("Contract says: “${text}”"), variant="caption"),
            b.text("c_pos", b.path("position"), variant="caption"),
            b.text("c_red", b.path("redline"), variant="caption"),
            b.text("c_src", b.path("source"), variant="caption"),
            b.choice("c_decision", "Decision", "decision", [("accept", "Accept as is"), ("redline", "Propose wording"),
                                                           ("escalate", "Escalate to legal")], chips=True),
            b.text_field("c_comment", "Note (needed to accept a fallback position)", "comment"),
            b.row("actions", ["pack"], justify="end"),
            *b.labelled_button("pack", "Build negotiation pack", "build_pack", variant="primary",
                               context={"clauses": b.path("/clauses")}, user_message="Built the negotiation pack"),
        ]
        data = {"kpi": {k: str(v) for k, v in counts.items()}, "clauses": cards}
        msgs = ([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)]
        reds = [h for cid, h, _ in sorted(CLAUSES, key=lambda c: PRIORITY_ORDER.index(PRIORITY.get(c[0], "Trade-able")))
                if findings[cid].grade == "red"]
        reply = (f"{counts['red']} clauses are outside the playbook, {counts['amber']} are acceptable fallbacks and "
                 f"{counts['green']} are fine. Most important to fix: " + ", ".join(r.split('. ', 1)[-1].lower() for r in reds[:3]) + ". "
                 "I've pre-set each clause to propose the playbook wording; change any decision before building the pack.")
        return Turn(reply=reply, messages=msgs, notes=notes)

    def _pack(self, session: Session, clauses: list) -> Turn:
        st = session.state
        findings = st["findings"]
        heading = {cid: h for cid, h, _ in CLAUSES}
        decided = {}
        for c in clauses if isinstance(clauses, list) else []:
            if not isinstance(c, dict) or c.get("id") not in findings:
                continue
            d = c.get("decision")
            d = d[0] if isinstance(d, list) and d else d
            decided[c["id"]] = (d if d in ("accept", "redline", "escalate") else "", str(c.get("comment") or "").strip())
        problems = []
        for cid, f in findings.items():
            d, note = decided.get(cid, (DEFAULT_DECISION[f.grade], ""))
            if not d:
                problems.append(f"{heading[cid]}: choose a decision.")
            elif d == "accept" and f.grade == "red":
                problems.append(f"{heading[cid]} is outside the playbook; only legal can accept it, so escalate it.")
            elif d == "accept" and f.grade == "amber" and len(note) < 10:
                problems.append(f"{heading[cid]}: add a short note on why the fallback is fine.")
            elif d == "redline" and not f.redline:
                problems.append(f"{heading[cid]} has no suggested wording; accept it or escalate it.")
        if problems:
            return Turn(reply="Not yet. " + " ".join(problems))
        rank = lambda cid: (PRIORITY_ORDER.index(PRIORITY.get(cid, "Trade-able")), [c for c, _, _ in CLAUSES].index(cid))  # noqa: E731
        redlines = sorted([cid for cid in findings if decided.get(cid, (DEFAULT_DECISION[findings[cid].grade],))[0] == "redline"], key=rank)
        escalated = sorted([cid for cid in findings if decided.get(cid, ("",))[0] == "escalate"], key=rank)
        accepted = [cid for cid in findings if decided.get(cid, (DEFAULT_DECISION[findings[cid].grade],))[0] == "accept"
                    and findings[cid].grade != "green"]
        text = {cid: t for cid, _, t in CLAUSES}
        cover = ("Hi,\n\nThanks for sending the Master Subscription Agreement. We've reviewed it and attached our "
                 "proposed changes. In order of importance to us:\n"
                 + "\n".join(f"{i}. {heading[c].split('. ', 1)[-1]}: {findings[c].finding.rstrip('.')}; we've proposed "
                             f"our standard wording." for i, c in enumerate(redlines, 1))
                 + ("\n\nOur legal team will follow up separately on: "
                    + ", ".join(heading[c].split('. ', 1)[-1] for c in escalated) + "." if escalated else "")
                 + "\n\nHappy to walk through these on a call.\n")
        data = {
            "redlines": [{"clause": heading[c], "priority": PRIORITY.get(c, ""), "now": text[c],
                          "proposed": findings[c].redline} for c in redlines],
            "escalated": [{"clause": heading[c], "why": findings[c].finding, "note": decided[c][1] or "–"}
                          for c in escalated] or [{"clause": "–", "why": "Nothing escalated", "note": ""}],
            "accepted": [{"clause": heading[c], "note": decided[c][1]} for c in accepted]
            or [{"clause": "–", "note": "No fallback positions accepted"}],
            "cover": cover,
        }
        old, sid = st.get("pack"), session.new_surface_id("pack")
        st["pack"] = sid
        st["live"].discard(old)
        st["live"].add(sid)
        comps = [
            b.card("root", "body"),
            b.column("body", ["hdr", "r_t", "redlines", "e_t", "escalated", "a_t", "accepted", "c_t", "cover"]),
            b.row("hdr", ["title", "badge"], align="center", justify="spaceBetween"),
            b.text("title", "## Negotiation pack"),
            b.status_badge("badge", "Draft, not sent", tone="attention"),
            b.text("r_t", "### Proposed changes, most important first"),
            b.data_table("redlines", [{"key": "clause", "label": "Clause"}, {"key": "priority", "label": "Priority"},
                                      {"key": "now", "label": "Contract says"},
                                      {"key": "proposed", "label": "We propose"}], b.path("/redlines")),
            b.text("e_t", "### For legal"),
            b.data_table("escalated", [{"key": "clause", "label": "Clause"}, {"key": "why", "label": "Why"},
                                       {"key": "note", "label": "Note"}], b.path("/escalated")),
            b.text("a_t", "### Fallbacks we accept"),
            b.data_table("accepted", [{"key": "clause", "label": "Clause"}, {"key": "note", "label": "Why it's fine"}],
                         b.path("/accepted")),
            b.text("c_t", "### Cover note to the vendor (edit before you send it yourself)"),
            b.text_field("cover", "Draft", "/cover", variant="longText"),
        ]
        return Turn(reply=f"Pack ready: {len(redlines)} proposed changes and {len(escalated)} for legal. "
                          "The cover note is a draft; nothing was sent.",
                    messages=([b.delete_surface(old)] if old else []) + [b.create_surface(sid, comps, data)])
