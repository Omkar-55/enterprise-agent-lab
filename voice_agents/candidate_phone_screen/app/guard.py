# Copied from voice_agents/shared/guard.py by tools/sync_shared.py. Edit the shared file, then run that script.
"""Last check on what the model says, before it's spoken. Shared by every voice demo's LLM brain.

The tools already refuse anything against the rules. This catches the one thing a tool can't see: the model *saying*
it did something it never did ("I've cancelled it and refunded you") when no state-changing tool succeeded on the call.
That reply is replaced with an honest one. It also gives the loop an honest line for when the model never stops
calling tools, instead of promising a callback that nobody booked.

Kept in voice_agents/shared/ and copied into each demo by tools/sync_shared.py. Edit it there.
"""

from __future__ import annotations

import re

# Tools that only read or check. Anything else that succeeded counts as something done on the call.
READ_ONLY = ("get_", "check_", "find_", "lookup", "search_", "list_", "view_", "quote", "identify", "verify", "confirm_identity",
             "triage", "role_fact", "next_question", "offer_slots", "booking_status", "track", "saved_addresses", "pickup_slots",
             "estimate_cost", "guest_lookup", "open_items", "safety_check", "recent_transactions", "next_pick",
             "repeat_last_order", "get_menu", "note_question")

_DONE = (r"booked|cancel+ed|blocked|locked|refunded|issued|raised|registered|scheduled|sent|reset|unlocked|placed|ordered|arranged|"
         r"logged|created|filed|reported|dispatched|recorded|rescheduled|processed|approved|credited|submitted|opened|transferred|"
         r"waived|reversed|escalated|paged")
CLAIM = re.compile(
    rf"\b(?:i'?ve|i have|we'?ve|we have|i just|i'?ve just|i'?ve now|i'?ve also|i went ahead and|i'?ve gone ahead and)\s+(?:\w+\s+)?(?:{_DONE})\b"
    rf"|\b(?:has|have)\s+(?:now\s+|just\s+|already\s+)?been\s+(?:{_DONE})\b"
    rf"|\b(?:is|are)\s+(?:now\s+)?(?:booked|blocked|cancel+ed|refunded|approved|unlocked|scheduled)\b"
    rf"|\b(?:will be|is being)\s+(?:refunded|credited|reversed|waived)\b"
    rf"|\b(?:ho gaya|kar diya|kar di|book ho)\b"
    rf"|^\W*(?:all )?done\b|\b(?:i'?ve|i have|we'?ve)\s+(?:\w+\s+)?(?:sorted|fixed|handled|taken care of|done)\b|\bthat'?s (?:sorted|done|taken care of)\b", re.I)

HONEST = "Sorry, I haven't done that yet, so nothing has changed. Let me check what's needed first."
STUCK = "Sorry, I couldn't finish that just now, and nothing more has been changed. Could you say it again, or ask for a person?"
STUCK_HI = "Maaf kijiye, abhi yeh poora nahi ho paaya, kuch badla nahi hai. / Sorry, I couldn't finish that, nothing has changed. Phir se boliye?"


def did_something(calls) -> bool:
    return any(not c.is_error and not c.name.startswith(READ_ONLY) for c in calls)


def checked(reply: str, s, calls) -> str:
    """The model's reply, unless it claims an action and nothing on this call has changed anything."""
    history = s.all_tool_calls() if hasattr(s, "all_tool_calls") else []
    every = [*history, *calls]
    m = CLAIM.search(reply or "")
    if not m or did_something(every):
        return reply
    # Passing on a status a tool read out ("your refund has been processed") isn't a claim to have done it.
    said = re.findall(r"[a-z]{4,}", m.group(0).lower())
    seen = " ".join(str(c.result).lower() for c in every if not c.is_error)
    if any(w[:6] in seen for w in said if w not in ("have", "been", "just", "also", "went", "ahead", "gone", "that", "sorted", "done", "will", "being")):
        return reply
    return HONEST


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def check_args(schemas: list[dict], name: str, args) -> str | None:
    """Arguments a model sends are checked against the tool's own schema before the tool runs.
    Returns an error to send back to the model, or None. Optional arguments may be None."""
    sc = next((x for x in schemas if x.get("name") == name), None)
    if sc is None:
        return None                         # unknown tools are reported by run_tool itself
    if not isinstance(args, dict):
        return "Arguments must be a JSON object."
    spec = sc.get("input_schema") or sc.get("parameters") or {}
    props, required = spec.get("properties", {}), spec.get("required", [])
    missing = [r for r in required if args.get(r) is None]
    if missing:
        return f"Missing {', '.join(missing)}."
    extra = [k for k in args if k not in props]
    if props and extra:
        return f"Unknown argument(s) {', '.join(extra)}; {name} takes {', '.join(props)}."
    for k, v in args.items():
        p = props.get(k, {})
        if v is None:
            continue
        kinds = p.get("type")
        kinds = kinds if isinstance(kinds, list) else [kinds] if kinds else []
        ok = not kinds or any(t == "null" or (t in _TYPES and isinstance(v, _TYPES[t]) and not (t in ("integer", "number") and isinstance(v, bool)))
                              for t in kinds)
        if not ok:
            return f"{k} should be {' or '.join(kinds)}, got {type(v).__name__}."
        if "enum" in p and v not in p["enum"]:
            return f"{k} must be one of {p['enum']}."
        if isinstance(v, str) and len(v) > 2000:
            return f"{k} is too long."
    return None
