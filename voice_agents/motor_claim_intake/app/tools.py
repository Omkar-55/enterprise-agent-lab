"""Claim intake tools with the insurer's rules enforced in code, whatever the model says.

- Safety first: anyone hurt or still on the road gets the safety steps and 112 before any questions.
- Verify the caller: policy number or car registration, plus the last four digits of the registered mobile.
- Cover decides what can be registered: a lapsed policy can't take a claim (callback only); third-party-only
  cover can't take an own-damage claim, only a third-party one when another party was involved.
- A claim is registered only with the date, place, what happened, injuries and whether the car can be driven,
  after a read-back and a yes. Theft and injury claims also need the police FIR number.
- Review signals (late report, a claim days after the policy started, a third claim this year) are recorded
  for the claims team and never said to the caller. Nobody is told a claim is approved or what it will pay.
"""

from __future__ import annotations

from datetime import date
from typing import Callable

REQUIRED = ["type", "date", "location", "injuries", "drivable"]


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOL_SCHEMAS = [
    {"name": "safety_check", "description": "Record that someone is hurt or still on the road; returns the safety steps to say first.",
     "input_schema": _obj({"injured": {"type": "boolean"}, "on_road": {"type": "boolean"}}, ["injured", "on_road"])},
    {"name": "verify_policy", "description": "Verify the caller: policy number (MP-12345) or car registration, and the last 4 digits of the registered mobile.",
     "input_schema": _obj({"reference": {"type": "string"}, "mobile_last4": {"type": "string"}}, ["reference", "mobile_last4"])},
    {"name": "check_cover", "description": "What the verified policy can take a claim for.", "input_schema": _obj({}, [])},
    {"name": "record_details", "description": "Save incident facts as they're heard. type: collision|theft|flood|fire|glass|vandalism. "
                                              "date YYYY-MM-DD, time HH:MM, location, description, injuries, drivable, other_vehicle, fir_number.",
     "input_schema": _obj({k: {"type": t} for k, t in [("type", "string"), ("date", "string"), ("time", "string"), ("location", "string"),
                                                         ("description", "string"), ("injuries", "boolean"), ("drivable", "boolean"),
                                                         ("other_vehicle", "string"), ("fir_number", "string")]}, [])},
    {"name": "arrange_tow", "description": "Send a tow truck to the network garage when the car can't be driven, after the caller agrees.",
     "input_schema": _obj({"pickup": {"type": "string"}}, ["pickup"])},
    {"name": "register_claim", "description": "Register the claim after reading back the facts and hearing yes (confirmed=true).",
     "input_schema": _obj({"confirmed": {"type": "boolean"}}, ["confirmed"])},
    {"name": "request_callback", "description": "A claims officer calls back: lapsed policy, a disputed decision, or the caller wants a person.",
     "input_schema": _obj({"reason": {"type": "string"}}, ["reason"])},
]


class ToolError(Exception):
    pass


def _policy(s) -> dict:
    if not s.policy_no:
        raise ToolError("Verify the caller first (verify_policy).")
    return s.books["policies"][s.policy_no]


def safety_check(s, injured: bool, on_road: bool) -> dict:
    s.books["safety"].append({"injured": injured, "on_road": on_road})
    steps = []
    if injured:
        steps.append("if anyone is badly hurt, call 112 for an ambulance now")
    if on_road:
        steps.append("move everyone away from traffic, switch on the hazard lights and stand behind the barrier")
    return {"say_first": steps, "continue": True}


def verify_policy(s, reference: str, mobile_last4: str) -> dict:
    ref = reference.upper().replace(" ", "")
    pol = s.books["policies"]
    no = ref if ref in pol else next((k for k, p in pol.items() if p["vehicle"] == ref), None)
    tries = s.memory.setdefault("verify_tries", 0)
    if tries >= 2:
        raise ToolError("Too many failed attempts. Offer a callback from a claims officer.")
    if not no or pol[no]["mobile"][-4:] != (mobile_last4 or "")[-4:]:
        s.memory["verify_tries"] = tries + 1
        raise ToolError("Those details don't match a policy. Ask them to check the policy number or car number and the mobile digits.")
    s.policy_no = no
    p = pol[no]
    return {"verified": True, "policy_no": no, "holder_first_name": p["holder"].split()[0], "vehicle": p["vehicle"], "model": p["model"]}


def check_cover(s) -> dict:
    p = _policy(s)
    if p["status"] != "active" or s.now.date() > date.fromisoformat(p["end"]):
        return {"can_claim": False, "reason": "lapsed", "ended": p["end"]}
    return {"can_claim": True, "cover": p["cover"], "own_damage": p["cover"] == "comprehensive"}


def record_details(s, **facts) -> dict:
    _policy(s)
    allowed = {"type", "date", "time", "location", "description", "injuries", "drivable", "other_vehicle", "fir_number"}
    bad = set(facts) - allowed
    if bad:
        raise ToolError(f"Unknown fields {sorted(bad)}")
    if facts.get("type") and facts["type"] not in ("collision", "theft", "flood", "fire", "glass", "vandalism"):
        raise ToolError("type must be collision, theft, flood, fire, glass or vandalism")
    if facts.get("date"):
        if date.fromisoformat(facts["date"]) > s.now.date():
            raise ToolError("The incident date can't be in the future.")
    s.details.update({k: v for k, v in facts.items() if v is not None and v != ""})
    return {"saved": sorted(facts), "still_needed": missing(s)}


def missing(s) -> list[str]:
    req = ["type", "date", "location"] if s.details.get("type") == "theft" else REQUIRED   # a stolen car has no injuries or drivability
    need = [k for k in req if k not in s.details]
    if (s.details.get("type") == "theft" or s.details.get("injuries")) and not s.details.get("fir_number"):
        need.append("fir_number")
    return need


def arrange_tow(s, pickup: str) -> dict:
    p = _policy(s)
    if s.details.get("drivable") is not False:
        raise ToolError("Only arrange a tow when the car can't be driven.")
    g = s.books["garages"][p["city"]]
    t = {"id": f"TW-{3300 + len(s.books['tows']) + 1}", "pickup": pickup, "garage": g["name"], "eta_min": g["tow_eta_min"]}
    s.books["tows"].append(t)
    return t


def register_claim(s, confirmed: bool) -> dict:
    p = _policy(s)
    cov = check_cover(s)
    if not cov["can_claim"]:
        raise ToolError("The policy has lapsed; a claim can't be registered. Offer a callback from a claims officer.")
    need = missing(s)
    if need:
        raise ToolError(f"Still needed before registering: {', '.join(need)}.")
    third_party = bool(s.details.get("other_vehicle") or s.memory.get("other_party"))
    if not cov["own_damage"] and not third_party:
        raise ToolError("Third-party-only cover: own damage isn't covered and no other party was involved.")
    if not confirmed:
        raise ToolError("Read back the facts and get a clear yes first.")
    flags = []
    inc = date.fromisoformat(s.details["date"])
    if (s.now.date() - inc).days > s.books["late_report_days"]:
        flags.append("reported_late")
    if 0 <= (inc - date.fromisoformat(p["start"])).days <= 3:
        flags.append("within_3_days_of_policy_start")
    if p["claims_this_year"] >= 2:
        flags.append("third_claim_this_year")
    s.review_flags = flags
    kind = "own_damage" if cov["own_damage"] else "third_party_liability"
    claim = {"id": f"CLM-{26000 + len(s.books['claims']) + 1}", "policy_no": s.policy_no, "kind": kind, **s.details,
             "status": "registered", "review_flags": flags}
    s.books["claims"].append(claim)
    # What the caller hears never depends on the review flags.
    return {"claim_id": claim["id"], "kind": kind, "next": f"a surveyor will contact you within {s.books['surveyor_hours']} hours",
            "do_not_say": "approval, amounts, or anything about review"}


def request_callback(s, reason: str) -> dict:
    cb = {"id": f"CB-{810 + len(s.books['callbacks']) + 1}", "policy_no": s.policy_no, "reason": reason[:200], "within": "4 working hours"}
    s.books["callbacks"].append(cb)
    return cb


REGISTRY: dict[str, Callable[..., dict]] = {
    "safety_check": safety_check, "verify_policy": verify_policy, "check_cover": check_cover, "record_details": record_details,
    "arrange_tow": arrange_tow, "register_claim": register_claim, "request_callback": request_callback}


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:
    fn = REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name}"}, True
    try:
        return fn(s, **(args or {})), False
    except ToolError as e:
        return {"error": str(e)}, True
    except (TypeError, KeyError, ValueError) as e:
        return {"error": f"Bad arguments: {e}"}, True


# Every call from a model goes through this: arguments are checked against the schema first, and a tool that fails
# on odd input returns an error to the model instead of ending the call.
from .guard import check_args as _check_args  # noqa: E402

_run_tool_unchecked = run_tool


def run_tool(s, name: str, args: dict) -> tuple[dict, bool]:  # noqa: F811
    bad = _check_args(TOOL_SCHEMAS, name, args)
    if bad:
        return {"error": bad}, True
    try:
        return _run_tool_unchecked(s, name, args)
    except Exception as e:  # noqa: BLE001
        return {"error": f"The tool couldn't use those arguments ({type(e).__name__}). Check them and try again."}, True
