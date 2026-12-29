"""Compliance evidence collector: test access and logging controls in two SaaS admin consoles and build an evidence pack.

Examples (run from computer_use_agents/):
    python -m compliance_evidence_agent.run                       # offline, scripted collection
    python -m compliance_evidence_agent.run --planner deepseek    # DeepSeek reads the consoles (DEEPSEEK_API_KEY)
    python -m compliance_evidence_agent.run --as-of 2027-03-31    # test as of another date
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.scripted import ScriptedPlanner
from cua_kit.server import serve

from .agent import Collected, collect_scripted, collect_with_model
from .apps.portals import LOGINS, PASSWORD, create_nimbus, create_relay
from .controls import Catalog, evaluate, expected_text, ground_setting, ground_users

HERE = Path(__file__).parent
NAMES = {"nimbus": "Nimbus Drive", "relay": "Relay Chat"}


class ReadOnlyGuard:
    """Evidence collection must not change what it is evidencing: no form submits, no edit screens, no Enter key."""

    def __init__(self, audit: AuditLog) -> None:
        self.audit, self.browser, self.refused = audit, None, []

    def __call__(self, context: BetaConfirmContext) -> bool:
        what = None
        if context.member == "navigate" and re.search(r"/edit\b", urlsplit(str(context.input.url)).path):
            what = f"open {context.input.url}"
        elif context.member == "key" and re.search(r"enter|return", context.input.text, re.I):
            what = "press Enter"
        elif context.member in ("left_click", "double_click") and self.browser is not None:
            form = self.browser.form_of(context.input.target)
            el = self.browser.element_summary(context.input.target)
            if (form.get("method") == "post" and form.get("is_submit")) or re.search(r"\bedit\b", el.get("text", ""), re.I):
                what = f"click \"{el.get('text') or el.get('label')}\""
        if what:
            self.refused.append(what)
            self.audit.approval(context.member, what, "refused", "policy (read-only evidence collection)")
            return False
        return True


def _login(base: str, app: str) -> httpx.Cookies:
    return httpx.post(f"{base}/login", data={"username": LOGINS[app][1], "password": PASSWORD}, follow_redirects=False, timeout=30).cookies


def ground(got: Collected, urls: dict[str, str], cookies: dict) -> tuple[dict, dict, list[str]]:
    settings, users, problems = {}, {}, []
    pages: dict[str, str] = {}

    def fetch(app: str, url: str) -> str | None:
        if urlsplit(url)._replace(path="", query="", fragment="").geturl() != urls[app]:
            problems.append(f"{NAMES[app]}: cited page {url} is not on that console")
            return None
        if url not in pages:
            pages[url] = httpx.get(url, cookies=cookies[app], timeout=30).text
        return pages[url]

    for (app, key), v in got.settings.items():
        raw = fetch(app, v["url"])
        if raw is None:
            continue
        if err := ground_setting(v["value"], raw):
            problems.append(f"{NAMES[app]} {key}: {err}")
        else:
            settings[(app, key)] = v
    for app, v in got.users.items():
        raw = fetch(app, v["url"])
        if raw is None:
            continue
        errs = ground_users(v["rows"], raw)
        problems += [f"{NAMES[app]} users: {e}" for e in errs]
        if not errs:
            users[app] = v
    return settings, users, problems


def capture(browser, urls_cited: list[str], folder: Path) -> list[dict]:
    """Screenshot and outline of every page cited as evidence, with SHA-256 hashes and capture time."""
    bot = ScriptedPlanner(browser)
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for i, url in enumerate(urls_cited, 1):
        bot.must("navigate", url=url)
        outline = bot.must("read_page", filter="all")
        stem = f"{i:02d}_{urlsplit(url).path.strip('/').replace('/', '_')}"
        png = browser.save_screenshot(folder / f"{stem}.png")
        txt = folder / f"{stem}.txt"
        txt.write_text(outline)
        items.append({"url": url, "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "screenshot": f"evidence/{png.name}", "screenshot_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                      "page_outline": f"evidence/{txt.name}", "page_outline_sha256": hashlib.sha256(txt.read_bytes()).hexdigest()})
    return items


def _renewer(app: str, base: str, cookies: dict):
    """Sign in again for the browser and for the harness's own reads (they share the session); the model never holds it."""
    def renew() -> dict:
        cookies[app] = httpx.post(f"{base}/login", data={"username": LOGINS[app][1], "password": PASSWORD},
                                  follow_redirects=False, timeout=30).cookies
        return {"name": LOGINS[app][0], "value": cookies[app].get(LOGINS[app][0]), "url": base}
    return renew


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--controls", type=Path, default=HERE / "controls.yaml")
    ap.add_argument("--as-of", type=lambda s: date.fromisoformat(s), default=None)
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    cat = Catalog.load(args.controls, args.as_of)

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"nimbus": create_nimbus(), "relay": create_relay()}

    with serve(apps["nimbus"]) as nd, serve(apps["relay"]) as rc:
        urls = {"nimbus": nd, "relay": rc}
        cookies = {a: _login(b, a) for a, b in urls.items()}
        guard = ReadOnlyGuard(audit)
        bc = [{"name": LOGINS[a][0], "value": cookies[a].get(LOGINS[a][0]), "url": b} for a, b in urls.items()]
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed,
                               executable_path=default_executable(), slow_mo_ms=args.slow_mo, cookies=bc,
                               url_policy=make_url_policy(list(urls.values())), confirm=guard,
                               relogin={b: _renewer(a, b, cookies) for a, b in urls.items()}) as browser:
            guard.browser = browser
            print(f"\n[1/4] Reading settings and user lists with the {args.planner} planner")
            needed = cat.settings_needed()
            if args.planner == "scripted":
                got = collect_scripted(browser, urls, needed)
            else:
                got = collect_with_model(browser, urls, needed, planner=args.planner, model=args.model)
            print(f"  {len(got.settings)} settings and {sum(len(u['rows']) for u in got.users.values())} user rows recorded")

            print("\n[2/4] Checking every value against the page it was read from")
            settings, users, problems = ground(got, urls, cookies)
            for p in problems:
                print(f"  ! {p}")

            print(f"\n[3/4] Testing {len(cat.checks)} checks for {len({c.control for c in cat.checks})} controls as of {cat.as_of}")
            evaluate(cat, settings, users)
            cited = list(dict.fromkeys(c.evidence_url for c in cat.checks if c.evidence_url))
            print(f"\n[4/4] Capturing evidence for {len(cited)} pages")
            items = capture(browser, cited, out / "evidence")

    changed = sum(len(a.state.changes) for a in apps.values())
    assert changed == 0, "evidence collection must not change settings"
    complete = all(c.result != "not evidenced" for c in cat.checks) and not problems
    _write(out, cat, users, items, problems, guard.refused, got, args, run_id, complete)
    print(f"\nEvidence pack: {out}\n")
    print((out / "evidence_index.md").read_text())
    return 0 if complete else 2


def _write(out: Path, cat: Catalog, users: dict, items: list[dict], problems: list[str], refused: list[str], got: Collected,
           args, run_id: str, complete: bool) -> None:
    shot = {i["url"]: i for i in items}
    controls: dict[str, list] = defaultdict(list)
    for c in cat.checks:
        controls[c.control].append(c)
    status = {cid: ("not evidenced" if any(c.result == "not evidenced" for c in cs) else
                    "fail" if any(c.result == "fail" for c in cs) else "pass") for cid, cs in controls.items()}
    lines = [f"# Control test evidence, as of {cat.as_of:%d %b %Y}", "",
             f"Run {run_id} | Planner: {args.planner} | Browser actions: {got.actions} | Pages captured: {len(items)}", "",
             f"Controls: {len(controls)} | Passed: {sum(v == 'pass' for v in status.values())} | Failed: "
             f"{sum(v == 'fail' for v in status.values())} | Not evidenced: {sum(v == 'not evidenced' for v in status.values())}", ""]
    if not complete:
        lines += ["**Incomplete: some values could not be matched to the page they came from. Do not file this pack.**", ""]
        lines += [f"- {p}" for p in problems] + [""]
    lines += ["| Control | Framework | App | Expected | Observed | Result | Evidence |", "|---|---|---|---|---|---|---|"]
    for c in cat.checks:
        ev = shot.get(c.evidence_url, {}).get("screenshot", "-")
        lines.append(f"| {c.control} {c.name} | {c.refs} | {NAMES[c.app]} | {expected_text(c)} | {c.observed or '-'} | "
                     f"**{c.result}** | {ev} |")
    fails = [c for c in cat.checks if c.result == "fail"]
    if fails:
        lines += ["", "## Exceptions", ""] + [f"- {c.control} {NAMES[c.app]}: {c.observed}" + (f" ({c.detail})" if c.detail else "")
                                            for c in fails]
    if refused:
        lines += ["", "Refused by policy (read-only collection): " + "; ".join(refused)]
    (out / "evidence_index.md").write_text("\n".join(lines) + "\n")

    (out / "manifest.json").write_text(json.dumps({
        "as_of": cat.as_of.isoformat(), "run": run_id, "planner": args.planner, "complete": complete,
        "controls": status,
        "checks": [{k: v for k, v in c.__dict__.items()} for c in cat.checks],
        "evidence": items,
    }, indent=2, default=str))
    for app, v in users.items():
        with (out / "evidence" / f"{app}_user_population.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["name", "email", "role", "last", "status"])
            w.writeheader()
            w.writerows(v["rows"])

    drafts = out / "remediation_drafts"
    drafts.mkdir(exist_ok=True)
    if complete:
        for c in fails:
            (drafts / f"{c.control}_{c.app}.md").write_text("\n".join([
                f"# {c.control}: {c.name} ({NAMES[c.app]})", "",
                f"Owner: {c.owner}", f"Framework: {c.refs}", f"Expected: {expected_text(c)}", f"Observed on {cat.as_of:%d %b %Y}: {c.observed}",
                *([f"Detail: {c.detail}"] if c.detail else []), f"Evidence: {shot.get(c.evidence_url, {}).get('screenshot', '-')}", "",
                "Please change the setting or record an approved exception, then reply with the date it was done so the control "
                "can be re-tested.", ""]))


if __name__ == "__main__":
    sys.exit(main())
