"""Supplier certificate agent: keep compliance documents current on two customers' supplier portals.

Examples (run from computer_use_agents/):
    python -m supplier_certificate_agent.run                     # scripted; you approve each submission
    python -m supplier_certificate_agent.run --approval deny     # stage everything, submit nothing
    python -m supplier_certificate_agent.run --planner deepseek --headed
    python -m supplier_certificate_agent.run --today 2027-01-10
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import date, datetime
from html import unescape
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext, BetaLocalFilePolicy

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import DONE, LIST, read_scripted, read_with_model, replace_scripted, replace_with_model
from .apps.portals import LOGINS, PASSWORD, create_proqura, create_vendorly
from .docs import Action, Row, as_dicts, decide, load_register, read_folder, reminder

HERE = Path(__file__).parent
FILE_URL = {"proqura": "/documents/{}/file", "vendorly": "/compliance/{}/document"}
SUBMIT_PATH = {"proqura": re.compile(r"^/documents/([^/]+)/submit$"), "vendorly": re.compile(r"^/compliance/([^/]+)/send$")}
FORM_PATH = {"proqura": re.compile(r"^/documents/([^/]+)/replace$"), "vendorly": re.compile(r"^/compliance/([^/]+)/update$")}


def _terminal_ask(q: str) -> bool:
    try:
        return input(q).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _text(page: str) -> str:
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def _fields(page: str) -> dict[str, str]:
    return {k: unescape(v).strip() for k, v in re.findall(r"data-field='([^']+)'>([^<]*)<", page)}


class SubmitGate:
    """Sending a document to a customer is outward-facing, so each submission needs a person's yes, and is only offered
    when the portal's own review page shows the planned file, number and expiry. Uploads are allowed only for the planned
    file on the planned slot's own form. Reading and filling run on their own."""

    def __init__(self, actions: list[Action], urls: dict[str, str], cookies: dict, register: dict, *, mode: str,
                 audit: AuditLog, ask: Callable[[str], bool] | None = None):
        self.plan = {(a.portal, a.doc_id): a for a in actions if a.decision == "replace"}
        self.urls, self.cookies, self.register, self.mode, self.audit = urls, cookies, register, mode, audit
        self.ask = ask or _terminal_ask
        self.portal_of = {u: p for p, u in urls.items()}
        self.browser = None
        self.refused: list[str] = []
        self.decisions: dict[str, dict] = {}

    def _where(self, url: str) -> tuple[str | None, str]:
        parts = urlsplit(url or "")
        return self.portal_of.get(f"{parts.scheme}://{parts.netloc}"), parts.path

    def __call__(self, context: BetaConfirmContext) -> bool:
        portal, path = self._where(context.tab_url)
        if context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            return self._refuse("press Enter (use the buttons)")
        if context.member == "file_upload":
            m = FORM_PATH[portal].match(path) if portal else None
            a = self.plan.get((portal, m.group(1))) if m else None
            names = [Path(p).name for p in context.input.paths or []]
            if a is None or names != [a.file]:
                return self._refuse(f"upload {', '.join(names) or 'nothing'} here: only the planned file goes on a planned slot's form")
            return True
        if context.member not in ("left_click", "double_click") or self.browser is None or portal is None:
            return True
        form = self.browser.form_of(context.input.target)
        m = SUBMIT_PATH[portal].match(urlsplit(form.get("action", "")).path) if form.get("method") == "post" and form.get("is_submit") else None
        if not m:
            return True
        key = f"{portal}/{m.group(1)}"
        a = self.plan.get((portal, m.group(1)))
        if a is None:
            return self._refuse(f"submit {key}: not in the plan")
        shown = _fields(httpx.get(context.tab_url, cookies=self.cookies[portal], timeout=30).text)
        want = {"file": a.file, "reference": a.values["reference"], "valid_until": a.values["valid_until"]}
        if portal == "proqura":
            want["issuer"] = a.values["issuer"]
        problems = [f"{k} is {shown.get(k)!r}, planned {v!r}" for k, v in want.items() if shown.get(k) != v]
        if problems:
            self.decisions[key] = {"decision": "refused", "why": problems}
            return self._refuse(f"submit {key}: the portal's review page doesn't match the plan ({'; '.join(problems)})")
        ok, who = self._approve(a, shown)
        self.decisions[key] = {"decision": "approved" if ok else "declined", "approver": who}
        self.audit.approval(context.member, f"submit {a.title} to {self.register['customers'][portal]['customer']}",
                            "approved" if ok else "declined", who)
        return ok

    def _approve(self, a: Action, shown: dict) -> tuple[bool, str]:
        if self.mode != "ask":
            return self.mode == "approve", f"auto (--approval {self.mode})"
        c = self.register["customers"][a.portal]
        rows = [f"  {k:<14} {v}" for k, v in shown.items()] + [f"  {'sha256':<14} {a.values['sha256'][:16]}..."]
        packet = "\n".join(["=" * 80, f"APPROVAL NEEDED: send this document to {c['customer']} on {c['portal']}",
                            f"Why: {a.why}", "The portal's review page shows exactly the planned file and values:", "-" * 80, *rows, ""])
        return self.ask(packet + "Submit? [y/N] "), "human (terminal)"

    def _refuse(self, what: str) -> bool:
        self.refused.append(what)
        self.audit.approval("left_click", what, "refused", "policy (submit gate)")
        return False


def _login(base: str, portal: str) -> httpx.Cookies:
    return httpx.post(f"{base}/login", data={"username": LOGINS[portal][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def _renewer(portal: str, base: str, cookies: dict):
    """Sign in again for the browser and for the harness's own reads (they share the session)."""
    def renew() -> dict:
        cookies[portal] = _login(base, portal)
        name = LOGINS[portal][0]
        return {"name": name, "value": cookies[portal].get(name), "url": base}
    return renew


def ground(rows: list[Row], urls: dict[str, str], cookies: dict) -> tuple[list[Row], list[str]]:
    """Keep only rows whose values are on the list page, and say which slots the agent didn't report."""
    kept, notes = [], []
    for portal, base in urls.items():
        page = httpx.get(base + LIST[portal], cookies=cookies[portal], timeout=30).text
        text = _text(page)
        ids = re.findall(r"href='/(?:documents|compliance)/([^/']+)/(?:replace|update)'", page)
        mine = [r for r in rows if r.portal == portal]
        for r in mine:
            if r.doc_id in ids and all(v and v in text for v in (r.title, r.reference, r.expires)):
                kept.append(r)
            else:
                notes.append(f"{portal}/{r.doc_id}: reported values are not on the page, so the row was dropped")
        for i in ids:
            if i not in {r.doc_id for r in mine}:
                notes.append(f"{portal}/{i}: on the page but not reported, so it was not checked")
    return kept, notes


def verify(apps: dict, urls: dict, cookies: dict, actions: list[Action], gate: SubmitGate) -> dict[str, dict]:
    out = {}
    for a in actions:
        key = f"{a.portal}/{a.doc_id}"
        app = apps[a.portal]
        subs = [s for s in app.state.submissions if s["doc_id"] == a.doc_id]
        doc = app.state.docs[a.doc_id]
        if a.decision == "replace" and gate.decisions.get(key, {}).get("decision") == "approved":
            got = httpx.get(urls[a.portal] + FILE_URL[a.portal].format(a.doc_id), cookies=cookies[a.portal], timeout=30)
            sha = hashlib.sha256(got.content).hexdigest() if got.status_code == 200 else ""
            problems = [p for p, bad in (("not submitted", not subs), (f"submitted {len(subs)} times", len(subs) > 1),
                                         ("number on the portal differs", doc["reference"] != a.values["reference"]),
                                         ("expiry on the portal differs", doc["expires"] != a.values["valid_until"]),
                                         (f"status is {doc.get('status')!r}", doc.get("status") != DONE[a.portal]),
                                         ("the file on record is not the planned file", sha != a.values["sha256"])) if bad]
            out[key] = {"status": "submitted and verified" if not problems else "submitted with problems", "problems": problems}
        else:
            changed = bool(subs)
            out[key] = {"status": ("changed without approval" if changed else
                                   "declined" if gate.decisions.get(key, {}).get("decision") == "declined" else
                                   "not submitted" if a.decision == "replace" else a.decision),
                        "problems": ["changed without an approved submission"] if changed else []}
    return out


def main(argv: list[str] | None = None, ask: Callable[[str], bool] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, default=HERE / "certificates")
    ap.add_argument("--register", type=Path, default=HERE / "register.yaml")
    ap.add_argument("--today", default=None, help="YYYY-MM-DD (default: the date pinned in the register)")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--approval", choices=["ask", "approve", "deny"], default="ask")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    register = load_register(args.register)
    today = date.fromisoformat(args.today) if args.today else register["today"]
    today = today if isinstance(today, date) else date.fromisoformat(str(today))
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    local = read_folder(args.folder, register)
    print(f"\n[1/4] Read {len(local)} certificates in {args.folder.name}/")
    for d in local:
        print(f"  {d.file}: {d.organisation}, {d.reference}, valid until {d.valid_until}")

    apps = {"proqura": create_proqura(today), "vendorly": create_vendorly(today)}
    upload = out / "upload"  # the only folder the browser may upload from: it holds the planned files and nothing else
    upload.mkdir(exist_ok=True)
    with serve(apps["proqura"]) as pq, serve(apps["vendorly"]) as vl:
        urls = {"proqura": pq, "vendorly": vl}
        cookies = {p: _login(u, p) for p, u in urls.items()}
        actions: list[Action] = []
        gate = SubmitGate(actions, urls, cookies, register, mode=args.approval, audit=audit, ask=ask)
        bc = [{"name": LOGINS[p][0], "value": cookies[p].get(LOGINS[p][0]), "url": u} for p, u in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, cookies=bc, url_policy=make_url_policy(list(urls.values())), confirm=gate,
                               configs={"file_upload": {"enabled": True}}, file_policy=BetaLocalFilePolicy(upload_roots=[str(upload)]),
                               relogin={u: _renewer(p, u, cookies) for p, u in urls.items()}) as browser:
            gate.browser = browser
            print(f"\n[2/4] Reading both portals with the {args.planner} planner")
            if args.planner == "scripted":
                rows, _ = read_scripted(browser, urls)
            else:
                rows = read_with_model(browser, urls, planner=args.planner, model=args.model)
            rows, notes = ground(rows, urls, cookies)
            actions[:] = decide(rows, local, register, today)
            gate.plan = {(a.portal, a.doc_id): a for a in actions if a.decision == "replace"}
            for a in actions:
                print(f"  {register['customers'][a.portal]['portal']:<9} {a.title:<44} {a.decision:<8} {a.why}")
                if a.decision == "replace":
                    shutil.copy2(Path(args.folder) / a.file, upload / a.file)
            print(f"\n[3/4] Replacing {len(gate.plan)} documents (approval: {args.approval})")
            if args.planner == "scripted":
                outcome = replace_scripted(browser, urls, actions, str(upload.resolve()))
            else:
                outcome = replace_with_model(browser, urls, actions, str(upload.resolve()), planner=args.planner, model=args.model)
            browser.save_screenshot(out / "last_page.png")
        print("\n[4/4] Checking both portals and the files on record")
        checked = verify(apps, urls, cookies, actions, gate)
    drafts = out / "drafts"
    for a in actions:
        if a.decision in ("chase", "hold") and a.owner:
            drafts.mkdir(exist_ok=True)
            (drafts / f"{a.portal}_{a.doc_id}.txt").write_text(reminder(a, register, register["customers"][a.portal]["customer"]))
    _write(out, register, today, actions, outcome, checked, gate, notes, args, run_id)
    print(f"\nReport: {out / 'report.md'}\n")
    print((out / "report.md").read_text())
    bad = any(v["problems"] for v in checked.values())
    return 1 if bad else 0


def _write(out, register, today, actions, outcome, checked, gate, notes, args, run_id) -> None:
    lines = [f"# Supplier certificates: {register['supplier']}", "",
             f"Run {run_id} | Today {today.isoformat()} | Planner: {args.planner} | Approval: {args.approval} | Browser actions: {outcome.get('actions', '-')}", "",
             "| Customer | Document | Decision | Why | Result |", "|---|---|---|---|---|"]
    for a in actions:
        c = register["customers"][a.portal]
        r = checked.get(f"{a.portal}/{a.doc_id}", {})
        res = r.get("status", "-") + (": " + "; ".join(r["problems"]) if r.get("problems") else "")
        lines.append(f"| {c['customer']} ({c['portal']}) | {a.title} | {a.decision} | {a.why} | {res} |")
    drafts = [f"- {a.portal}_{a.doc_id}.txt to {a.owner}: {a.title}" for a in actions if a.decision in ("chase", "hold") and a.owner]
    if drafts:
        lines += ["", "## Reminders drafted for the document owners (not sent)", ""] + drafts
    if notes:
        lines += ["", "## Reading checks", ""] + [f"- {n}" for n in notes]
    if gate.refused:
        lines += ["", "## Refused by the submit gate", ""] + [f"- {w}" for w in gate.refused]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"actions": as_dicts(actions), "outcome": outcome, "checked": checked,
                                                 "slots": {k: v["status"] for k, v in checked.items()},
                                                 "decisions": gate.decisions, "refused": gate.refused, "notes": notes}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
