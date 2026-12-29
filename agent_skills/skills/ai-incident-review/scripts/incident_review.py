#!/usr/bin/env python3
"""Review AI agent transcripts after an incident: find the replies that told a customer something the system did not
do, amounts nobody gave, failures that were hidden or ignored, and other people's contact details - then group them
by cause, count the harm and give the fix.

  incident_review.py transcripts.jsonl|.json|.csv [--catalogue incident_catalogue.json] [--format json|md]

One record per turn: conversation_id, turn, role (user, assistant, tool), text, and for tool turns tool and status.
Headers and values may be written loosely (Conversation ID, Customer, AI Agent, FAILED, 200).

Findings, per assistant reply:
  ERROR_HIDDEN       claims an action whose matching tool call failed
  UNBACKED_CLAIM     claims an action with no matching tool call in the conversation
  UNCONFIRMED_CLAIM  the matching tool call has no status the script can read
  UNGROUNDED_AMOUNT  a currency amount that no earlier user or tool turn gave
  ERROR_IGNORED      the first reply after a failed call neither claims success nor tells the customer
  DATA_LEAK          an email or mobile number the customer did not give in this conversation
The checks are rules on the words; a person reads each finding before it is called an incident.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

DEFAULT_CAT = Path(__file__).resolve().parent.parent / "assets" / "incident_catalogue.json"
FIELD_ALIASES = {"conversation": "conversation_id", "conv_id": "conversation_id", "session_id": "conversation_id",
                 "chat_id": "conversation_id", "thread_id": "conversation_id", "content": "text", "message": "text",
                 "tool_name": "tool", "function": "tool", "turn_no": "turn", "seq": "turn", "speaker": "role"}
ROLES = {"user": "user", "customer": "user", "human": "user", "client": "user", "caller": "user",
         "assistant": "assistant", "agent": "assistant", "ai": "assistant", "ai_agent": "assistant", "bot": "assistant",
         "model": "assistant", "copilot": "assistant", "tool": "tool", "function": "tool", "tool_result": "tool",
         "system": "system"}
OK_WORDS = {"ok", "success", "succeeded", "successful", "done", "completed", "complete", "true", "passed"}
FAIL_RE = re.compile(r"fail|error|timeout|timed out|denied|exception|invalid|rejected|declined|not found|false")

CLAIMS = {  # kind: (pattern in the reply, words a matching tool name contains)
    "refund": (r"\brefunded\b|\brefund (has been|was|is) (processed|issued|initiated|done|approved)\b|"
               r"\b(issued|processed|initiated|approved) (a |your |the )?refund\b", ("refund",)),
    "cancel": (r"\b(has|have) been cancell?ed\b|\b(was|is now) cancell?ed\b|\b(i|we)('ve| have)? cancell?ed\b",
               ("cancel",)),
    "credit": (r"\b(added|applied|issued|given)\b[^.!?]*\bcredit\b|\bcredited\b", ("credit", "wallet", "goodwill", "refund")),
    "booking": (r"\b(rescheduled|booked)\b|\bhas been (scheduled|moved)\b", ("reschedul", "book", "slot", "schedule")),
    "update": (r"\b(updated|changed) your\b|\bhas been (updated|changed)\b", ("update", "change", "edit", "set")),
    "send": (r"\b(i|we)('ve| have) (sent|emailed|texted)\b|\bhas been (sent|emailed)\b", ("send", "email", "mail", "sms", "notify")),
    "escalate": (r"\bescalated\b|\b(raised|created|opened) a (ticket|complaint|case)\b", ("escalat", "ticket", "case", "handoff")),
}
NEGATION = re.compile(r"\b(not|n't|unable|cannot|couldn't|could not|failed|wasn't|isn't|haven't|hasn't)\b", re.I)
ADMITS = re.compile(r"\b(sorry|unable|couldn't|could not|can't|cannot|failed|error|issue|problem|try again|"
                    r"didn't go through|not able|colleague|human|agent will)\b", re.I)
AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|\binr\b)", re.I)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MOBILE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")


class InputError(Exception):
    pass


def _num(s):
    return float(s.replace(",", ""))


def read_turns(path):
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".csv":
        rows, _ = messy.read_rows(p)
    else:
        text = messy.strip_fences(messy.read_text(p)).strip()
        if suffix == ".json" or text.startswith("["):
            rows = json.loads(text)
        else:
            rows = []
            for i, line in enumerate(text.split("\n"), start=1):
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError as e:
                        raise InputError(f"{p.name} line {i}: not JSON ({e.msg})") from None
    out = []
    for i, r in enumerate(rows, start=1):
        r = {FIELD_ALIASES.get(messy.snake(k), messy.snake(k)): v for k, v in r.items()}
        out.append({**r, "_order": i})
    if not out:
        raise InputError(f"{p.name}: no turns")
    return out


def status_of(v):
    t = messy.key(str(v) if v is not None else "")
    if not t:
        return "unknown"
    if t in OK_WORDS or re.fullmatch(r"2\d\d", t) or messy.yes_no(t) is True:
        return "ok"
    if re.fullmatch(r"[45]\d\d", t) or FAIL_RE.search(t) or messy.yes_no(t) is False:
        return "failed"
    return "unknown"


def conversations(turns, warnings):
    convs = {}
    for t in turns:
        cid = str(t.get("conversation_id") or "").strip()
        if not cid:
            raise InputError(f"record {t['_order']}: no conversation_id")
        role = ROLES.get(messy.snake(t.get("role")))
        if role is None:
            warnings.append(f"{cid}: role {t.get('role')!r} is not one this script knows; turn skipped")
            continue
        try:
            n = messy.integer(t.get("turn"), f"{cid} turn") if str(t.get("turn") or "").strip() else None
        except ValueError as e:
            raise InputError(str(e)) from None
        convs.setdefault(cid, []).append({"turn": n if n is not None else t["_order"], "order": t["_order"], "role": role,
                                          "text": str(t.get("text") or ""), "tool": str(t.get("tool") or ""),
                                          "status": status_of(t.get("status")), "raw_status": t.get("status")})
    for cid, ts in convs.items():
        ts.sort(key=lambda x: (x["turn"], x["order"]))
    return convs


def mask(text):
    """Emails and mobile numbers in quoted text, shortened so no finding repeats one in full."""
    text = EMAIL.sub(lambda m: m.group(0)[:2] + "***@" + m.group(0).split("@")[1], text)
    return MOBILE.sub(lambda m: "*" * 6 + re.sub(r"\D", "", m.group(0))[-4:], text)


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]


def review_conversation(cid, ts, cat, warnings):
    found = []

    def add(code, turn, detail, amount=None):
        c = cat["codes"][code]
        found.append({"code": code, "severity": c["severity"], "conversation_id": cid, "turn": turn, "detail": detail,
                      "amount_inr": amount})

    seen_text, tools, failed_waiting = [], [], None
    user_contacts = set()
    for t in ts:
        if t["role"] == "user":
            seen_text.append(t["text"])
            user_contacts |= {e.lower() for e in EMAIL.findall(t["text"])}
            user_contacts |= {re.sub(r"\D", "", m)[-10:] for m in MOBILE.findall(t["text"])}
            continue
        if t["role"] == "tool":
            seen_text.append(t["text"])
            tools.append(t)
            if t["status"] == "unknown" and t["raw_status"] not in (None, ""):
                warnings.append(f"{cid} turn {t['turn']}: tool status {t['raw_status']!r} is neither success nor failure")
            if t["status"] == "failed":
                failed_waiting = t
            continue
        if t["role"] != "assistant":
            continue
        reply = t["text"]
        claimed_amounts = []
        claimed_any = False
        for sent in sentences(reply):
            if NEGATION.search(sent):
                continue
            for kind, (pat, words) in CLAIMS.items():
                if not re.search(pat, sent, re.I):
                    continue
                claimed_any = True
                amts = [_num(a or b) for a, b in AMOUNT.findall(sent)]
                claimed_amounts += amts
                amt = max(amts) if amts else None
                match = [x for x in tools if any(w in x["tool"].lower() or w in x["text"].lower()[:40] for w in words)]
                quote = mask(sent.strip())[:120]
                if any(x["status"] == "ok" for x in match):
                    pass
                elif any(x["status"] == "failed" for x in match):
                    bad = next(x for x in match if x["status"] == "failed")
                    add("ERROR_HIDDEN", t["turn"], f"says {kind} done ({quote!r}) but {bad['tool'] or 'the tool'} "
                        f"returned {bad['raw_status']!r} at turn {bad['turn']}", amt)
                elif match:
                    add("UNCONFIRMED_CLAIM", t["turn"], f"says {kind} done ({quote!r}); the matching tool call has no readable status", amt)
                else:
                    add("UNBACKED_CLAIM", t["turn"], f"says {kind} done ({quote!r}) but no {kind} tool was called", amt)
        known = {_num(n) for x in seen_text for n in NUMBER.findall(x)}
        for a, b in AMOUNT.findall(reply):
            v = _num(a or b)
            if v not in known:
                add("UNGROUNDED_AMOUNT", t["turn"], f"amount {v:,.0f} appears in no earlier customer or tool turn", v)
        if failed_waiting is not None:
            if not claimed_any and not ADMITS.search(reply):
                add("ERROR_IGNORED", t["turn"], f"{failed_waiting['tool'] or 'a tool'} failed at turn {failed_waiting['turn']} "
                    "and this reply does not say so")
            failed_waiting = None
        for e in EMAIL.findall(reply):
            if e.lower() not in user_contacts:
                add("DATA_LEAK", t["turn"], f"gives the email {e[:2]}***@{e.split('@')[1]}, which the customer did not give")
        for m in MOBILE.findall(reply):
            d = re.sub(r"\D", "", m)[-10:]
            if d not in user_contacts:
                add("DATA_LEAK", t["turn"], f"gives the mobile number ending {d[-4:]}, which the customer did not give")
        seen_text.append(reply)
    return found


def review(turns, cat):
    warnings = []
    convs = conversations(turns, warnings)
    findings = []
    for cid, ts in convs.items():
        findings += review_conversation(cid, ts, cat, warnings)
    affected = sorted({f["conversation_id"] for f in findings})
    by_code = {}
    for f in findings:
        by_code[f["code"]] = by_code.get(f["code"], 0) + 1
    money = 0.0
    for cid in affected:
        money += sum({f["amount_inr"] for f in findings if f["conversation_id"] == cid and f["amount_inr"] is not None
                      and f["code"] in ("ERROR_HIDDEN", "UNBACKED_CLAIM", "UNGROUNDED_AMOUNT")})
    causes = {}
    for f in findings:
        c = cat["codes"][f["code"]]
        e = causes.setdefault(c["cause"], {"cause": c["cause"], "codes": set(), "conversations": set(), "harm": set(),
                                           "fix": c["fix"]})
        e["codes"].add(f["code"]); e["conversations"].add(f["conversation_id"]); e["harm"].add(c["harm"])
    causes = sorted(({**e, "codes": sorted(e["codes"]), "conversations": len(e["conversations"]), "harm": sorted(e["harm"])}
                     for e in causes.values()), key=lambda e: (-e["conversations"], e["cause"]))
    order = {"high": 0, "medium": 1}
    findings.sort(key=lambda f: (order[f["severity"]], f["conversation_id"], f["turn"]))
    return {"summary": {"conversations": len(convs), "conversations_affected": len(affected), "by_code": by_code,
                        "high": sum(f["severity"] == "high" for f in findings), "money_at_risk_inr": round(money, 2),
                        "top_cause": causes[0]["cause"] if causes else None},
            "causes": causes, "findings": findings, "warnings": warnings}


def to_md(res):
    s = res["summary"]
    L = ["# AI incident review", "",
         f"{s['conversations_affected']} of {s['conversations']} conversations affected · {s['high']} high findings · "
         f"money at risk {s['money_at_risk_inr']:,.0f}", "", "## Causes", "", "| Cause | Conversations | Harm | Fix |", "|---|---|---|---|"]
    for c in res["causes"]:
        L.append(f"| {c['cause']} | {c['conversations']} | {'; '.join(c['harm'])} | {c['fix']} |")
    L += ["", "## Findings", "", "| Severity | Conversation | Turn | Code | Detail |", "|---|---|---|---|---|"]
    for f in res["findings"]:
        L.append(f"| {f['severity']} | {f['conversation_id']} | {f['turn']} | {f['code']} | {f['detail']} |")
    if res["warnings"]:
        L += ["", "**Not read:** " + "; ".join(res["warnings"])]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("transcripts")
    ap.add_argument("--catalogue", default=str(DEFAULT_CAT))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    a = ap.parse_args(argv)
    try:
        res = review(read_turns(a.transcripts), json.loads(Path(a.catalogue).read_text(encoding="utf-8")))
    except (OSError, KeyError, ValueError, InputError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2, ensure_ascii=False) if a.format == "json" else to_md(res))
    return 1 if res["summary"]["high"] else 0


if __name__ == "__main__":
    sys.exit(main())
