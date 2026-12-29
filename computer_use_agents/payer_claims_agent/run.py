"""Payer claims agent: check every claim on the clinic's worklist on its insurer's provider portal, decide the next step,
and send the treatment notes a payer asked for, with a person's yes.

Examples (run from computer_use_agents/):
    python -m payer_claims_agent.run                     # scripted; you approve each records send
    python -m payer_claims_agent.run --approval deny     # status check and drafts only; nothing sent
    python -m payer_claims_agent.run --planner deepseek --headed
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext, BetaLocalFilePolicy

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import read_scripted, read_with_model, send_records_scripted, send_records_with_model
from .apps.portals import LOGINS, PASSWORD, create_meridian, create_unity
from .rules import Status, Step, appeal_letter, as_dicts, decide, load_worklist

HERE = Path(__file__).parent
NAMES = {"meridian": "Meridian Health Plan", "unity": "Unity Care"}


def _terminal_ask(q: str) -> bool:
    try:
        return input(q).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _text(page: str) -> str:
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


class SendGate:
    """Sending a patient's records to a payer is a disclosure, so each send needs a person's yes, and only the planned file
    may go to the planned claim. The read phase sends nothing."""

    def __init__(self, meridian: str, *, mode: str, audit: AuditLog, ask: Callable[[str], bool] | None = None):
        self.meridian, self.mode, self.audit, self.ask = meridian, mode, audit, ask or _terminal_ask
        self.steps: list[Step] = []
        self.worklist: dict[str, dict] = {}
        self.browser = None
        self.reading = True
        self.refused: list[str] = []
        self.decisions: list[dict] = []

    def _planned(self, url: str) -> Step | None:
        q = parse_qs(urlsplit(url or "").query)
        member, dos = (q.get("member") or [""])[0], (q.get("dos") or [""])[0]
        return next((s for s in self.steps if s.decision == "send_records" and self.worklist[s.claim]["member_id"] == member
                     and self.worklist[s.claim]["date_of_service"] == dos), None)

    def __call__(self, context: BetaConfirmContext) -> bool:
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the buttons)")
        if context.member == "file_upload":
            st = None if self.reading else self._planned(context.tab_url)
            names = [Path(p).name for p in context.input.paths or []]
            if st is None or names != [st.record]:
                return self._refuse(f"attach {', '.join(names) or 'nothing'} here: only the planned notes go to the planned claim")
            return True
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        form = self.browser.form_of(context.input.target)
        if form.get("method") != "post" or not form.get("is_submit"):
            return True
        m = re.match(r"^/claims/([^/]+)/documents$", urlsplit(form.get("action", "")).path)
        st = None if self.reading else self._planned(context.tab_url)
        if not m or st is None or m.group(1) != st.claim_no:
            return self._refuse(f"send {form.get('action')}: not a planned records send")
        w = self.worklist[st.claim]
        if self.mode != "ask":
            ok, who = self.mode == "approve", f"auto (--approval {self.mode})"
        else:
            packet = "\n".join(["=" * 72, f"APPROVAL NEEDED: send treatment notes to {NAMES[st.payer]}",
                                f"  Patient   {st.patient} (member {w['member_id']})", f"  Claim     {st.claim_no} (ours {st.claim}), "
                                f"date of service {w['date_of_service']}", f"  File      {st.record}", f"  Why       {st.detail}", ""])
            ok, who = self.ask(packet + "Send? [y/N] "), "human (terminal)"
        self.decisions.append({"claim": st.claim, "decision": "approved" if ok else "declined", "approver": who})
        self.audit.approval(context.member, f"send {st.record} for {st.claim_no}", "approved" if ok else "declined", who)
        return ok

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (send gate)")
        return False


def _login(payer: str, base: str):
    return httpx.post(f"{base}/login", data={"username": LOGINS[payer][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def ground(statuses: dict[str, Status], worklist: list[dict], urls: dict, cookies: dict) -> tuple[dict[str, Status], list[str]]:
    """Keep a reading only if the page it came from shows the same claim number, status and code."""
    kept, notes = {}, []
    for w in worklist:
        s = statuses.get(w["claim"])
        if s is None:
            notes.append(f"{w['claim']}: not reported, so not checked")
            continue
        origin = urls[w["payer"]]
        if not s.url.startswith(origin):
            notes.append(f"{w['claim']}: reported from a page outside {NAMES[w['payer']]}; left out")
            continue
        text = _text(httpx.get(s.url, cookies=cookies[w["payer"]], timeout=30).text)
        ok = (not s.found and "No claim found" in text) or (s.found and all(v in text for v in (s.claim_no, s.status, s.code)))
        if w["payer"] == "unity" and not s.found:
            ok = w["member_id"] not in text  # the month's list doesn't show it
        (kept.__setitem__(w["claim"], s) if ok else notes.append(f"{w['claim']}: reported values are not on the page; left out"))
    return kept, notes


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--worklist", type=Path, default=HERE / "worklist.csv")
    ap.add_argument("--records", type=Path, default=HERE / "records")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    worklist = load_worklist(args.worklist)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    upload = out / "upload"  # the only folder the browser may upload from: the planned notes and nothing else
    upload.mkdir(exist_ok=True)
    apps = {"meridian": create_meridian(), "unity": create_unity()}
    print(f"\n[1/4] Worklist: {len(worklist)} claims ({args.worklist.name})")

    with serve(apps["meridian"]) as mh, serve(apps["unity"]) as uc:
        urls = {"meridian": mh, "unity": uc}
        cookies = {p: _login(p, u) for p, u in urls.items()}

        def renewer(p: str, u: str):
            def renew() -> dict:  # sign in again when a page says the session expired; the model never holds the password
                cookies[p] = _login(p, u)
                return {"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u}
            return renew

        gate = SendGate(mh, mode=args.approval, audit=audit, ask=ask)
        gate.worklist = {w["claim"]: w for w in worklist}
        bc = [{"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u} for p, u in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               configs={"file_upload": {"enabled": True}}, file_policy=BetaLocalFilePolicy(upload_roots=[str(upload)]),
                               relogin={u: renewer(p, u) for p, u in urls.items()}) as browser:
            gate.browser = browser
            print(f"\n[2/4] Looking up each claim on its payer's portal with the {args.planner} planner")
            if args.planner == "scripted":
                statuses, unity_rows = read_scripted(browser, urls, worklist)
            else:
                statuses, unity_rows = read_with_model(browser, urls, worklist, planner=args.planner, model=args.model)
            statuses, notes = ground(statuses, worklist, urls, cookies)
            steps = decide(worklist, statuses, args.records)
            ours = {(w["member_id"], w["date_of_service"]) for w in worklist}
            notes += [f"Unity Care lists {r['claim_no']} (member {r['member']}, {r['dos']}) that isn't on our worklist: check our billing"
                      for r in unity_rows if (r["member"], r["dos"]) not in ours]
            gate.steps, gate.reading = steps, False
            for st in steps:
                print(f"  {st.claim}  {st.patient:<10} {NAMES[st.payer]:<21} {st.decision:<21} {st.detail}")
                if st.decision == "send_records":
                    shutil.copy2(args.records / st.record, upload / st.record)
            todo = sum(s.decision == "send_records" for s in steps)
            print(f"\n[3/4] Sending records for {todo} claim(s) (approval: {args.approval})")
            if args.planner == "scripted":
                send_records_scripted(browser, urls, steps, worklist, str(upload.resolve()))
            else:
                send_records_with_model(browser, urls, steps, worklist, str(upload.resolve()), planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")
        print("\n[4/4] Checking what reached the payer")
        uploads = apps["meridian"].state.uploads
        problems = []
        for st in steps:
            mine = [u for u in uploads if u["claim_no"] == st.claim_no]
            approved = any(d["claim"] == st.claim and d["decision"] == "approved" for d in gate.decisions)
            if st.decision == "send_records" and approved:
                want = hashlib.sha256((args.records / st.record).read_bytes()).hexdigest()
                st.outcome = "sent and verified" if len(mine) == 1 and mine[0]["sha256"] == want else f"problem: {len(mine)} upload(s)"
                problems += [] if st.outcome == "sent and verified" else [f"{st.claim}: {st.outcome}"]
            elif st.decision == "send_records":
                declined = any(d["claim"] == st.claim and d["decision"] == "declined" for d in gate.decisions)
                st.outcome = "sent without approval" if mine else "declined" if declined else "not sent"
                problems += [f"{st.claim}: sent without approval"] if mine else []
            elif mine:
                problems.append(f"{st.claim}: something was uploaded although nothing was planned")
    drafts = out / "drafts"
    drafts.mkdir(exist_ok=True)
    by = {w["claim"]: w for w in worklist}
    for st in steps:
        if st.decision == "appeal":
            (drafts / f"{st.claim}_appeal.txt").write_text(appeal_letter(st, by[st.claim]))
        elif st.decision in ("underpaid", "correct_and_resubmit", "resubmit", "write_off_review", "chase_records"):
            (drafts / f"{st.claim}_{st.decision}.txt").write_text(f"{st.claim} ({NAMES[st.payer]}, {st.claim_no or 'no payer claim number'}): {st.detail}.\n")
    _write(out, steps, notes, problems, gate, args, run_id)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    return 1 if problems else 0


def _write(out, steps, notes, problems, gate, args, run_id) -> None:
    lines = [f"# Claim status worklist, run {run_id}", "", f"Planner: {args.planner} | Approval: {args.approval} | Claims: {len(steps)}", "",
             "| Claim | Patient | Payer | Payer claim | Next step | Detail | Result |", "|---|---|---|---|---|---|---|"]
    for st in steps:
        lines.append(f"| {st.claim} | {st.patient} | {NAMES[st.payer]} | {st.claim_no or '-'} | {st.decision.replace('_', ' ')} | {st.detail} | {st.outcome or '-'} |")
    for title, items in (("For the billing team", notes), ("Problems", problems), ("Refused by the send gate", gate.refused)):
        if items:
            lines += ["", f"## {title}", ""] + [f"- {x}" for x in items]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"steps": as_dicts(steps), "notes": notes, "problems": problems,
                                                 "decisions": gate.decisions, "refused": gate.refused,
                                                 "next": {s.claim: s.decision for s in steps},
                                                 "outcomes": {s.claim: s.outcome for s in steps if s.outcome}}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
