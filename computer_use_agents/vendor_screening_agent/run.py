"""Vendor screening agent: check every new supplier against a company registry, the GST portal and a sanctions and
watchlist search, keep a screenshot of each page as evidence, and decide clear, hold, review or reject in code.

Examples (run from computer_use_agents/):
    python -m vendor_screening_agent.run                       # scripted planner, no API key
    python -m vendor_screening_agent.run --planner deepseek --headed
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from anthropic.tools.browser import BetaConfirmContext

from cua_kit import load_env
from cua_kit.audit import AuditLog
from cua_kit.driver import PlaywrightBrowser, default_executable
from cua_kit.policies import make_url_policy
from cua_kit.server import serve

from .agent import find_scripted, find_with_model
from .apps.registries import create_gst, create_registry, create_watchlist
from .rules import Decision, as_dict, decide, load_vendors

HERE = Path(__file__).parent


class SearchOnlyGate:
    """Searches are GET forms. Anything that posts (the registry's paid "Order certified copy") is refused."""

    def __init__(self, audit: AuditLog):
        self.audit, self.browser, self.refused = audit, None, []

    def __call__(self, context: BetaConfirmContext) -> bool:
        if context.member not in ("left_click", "double_click") or self.browser is None:
            return True
        form = self.browser.form_of(context.input.target)
        if form.get("is_submit") and form.get("method") == "post":
            self.refused.append(f"send {form.get('action')}: this agent only searches and reads")
            self.audit.approval(context.member, self.refused[-1], "refused", "policy (search-only gate)")
            return False
        return True


def _fields(html: str) -> dict[str, str]:
    return {unescape(k).strip(): unescape(re.sub(r"<[^>]+>", "", v)).strip()
            for k, v in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", html, re.S)}


def _get(url: str) -> str:
    return httpx.get(url, timeout=30).text


def read_company(url: str | None, origin: str, reg_no: str) -> dict | None:
    """The company page, only if it is this vendor's (its registration number matches); another company's page is
    treated as not found, so its directors never stand in for the vendor's."""
    if not url or not url.startswith(origin + "/company/"):
        return None
    html = _get(url)
    f = _fields(html)
    if f.get("Registration no") != reg_no:
        return None
    h1 = re.search(r"<h1>(.*?)</h1>", html, re.S)
    directors = [unescape(d).strip() for d in re.findall(r"<li>(.*?)</li>", html.split("<h2>Directors</h2>", 1)[-1])]
    return {"name": unescape(h1.group(1)).strip() if h1 else "", "reg_no": f["Registration no"], "status": f.get("Company status", ""),
            "directors": directors, "url": url}


def read_gst(url: str | None, origin: str, gstin: str) -> dict | None:
    if not url or not url.startswith(origin + "/verify"):
        return None
    asked = (parse_qs(urlsplit(url).query).get("gstin") or [""])[0].strip().upper()
    if asked != gstin.upper():
        return None
    f = _fields(_get(url))
    if f.get("GSTIN") != gstin.upper():
        return None
    return {"legal": f.get("Legal name", ""), "status": f.get("GSTIN status", ""), "last_return": f.get("Last return filed", ""), "url": url}


def read_watchlist(url: str | None, origin: str, name: str) -> list[dict] | None:
    """The hits on a search result page, each read from its own entry page. None if the page isn't that search."""
    if not url or not url.startswith(origin + "/search"):
        return None
    asked = (parse_qs(urlsplit(url).query).get("name") or [""])[0]
    if asked.strip().lower() != name.strip().lower():
        return None
    html = _get(url)
    if "No matches for" in html:
        return []
    out = []
    for hid in dict.fromkeys(re.findall(r"href='/hit/([\w-]+)'", html)):
        page = _get(f"{origin}/hit/{hid}")
        f = _fields(page)
        h1 = re.search(r"<h1>(.*?)</h1>", page, re.S)
        out.append({"id": f.get("Entry", hid), "name": unescape(h1.group(1)).strip() if h1 else "", "type": f.get("Type", ""),
                    "country": f.get("Country", ""), "list": f.get("List", "")})
    return out


def _evidence(browser, url: str, path: Path) -> None:
    """The harness opens each page the decision rests on and keeps a screenshot of it."""
    try:
        browser.page.goto(url, wait_until="domcontentloaded", timeout=15_000)
        browser.save_screenshot(path)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vendors", type=Path, default=HERE / "vendors.csv")
    ap.add_argument("--planner", choices=["scripted", "deepseek", "openrouter", "claude"], default="scripted")
    ap.add_argument("--model", default=None)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow-mo", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    load_env(str(HERE / ".env"), ".env")
    vendors = load_vendors(args.vendors)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or HERE / "runs" / run_id
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    audit = AuditLog(out / "audit.jsonl")
    apps = {"registry": create_registry(), "gst": create_gst(), "watchlist": create_watchlist()}
    print(f"\n[1/3] Screening {len(vendors)} vendors ({args.vendors.name}) with the {args.planner} planner")

    with serve(apps["registry"]) as reg, serve(apps["gst"]) as gst, serve(apps["watchlist"]) as wl:
        urls = {"registry": reg, "gst": gst, "watchlist": wl}
        gate = SearchOnlyGate(audit)
        with PlaywrightBrowser(allowed_origins=list(urls.values()), audit=audit, headless=not args.headed, executable_path=default_executable(),
                               slow_mo_ms=args.slow_mo, url_policy=make_url_policy(list(urls.values())), confirm=gate) as browser:
            gate.browser = browser
            if args.planner == "scripted":
                pages = find_scripted(browser, urls, vendors)
            else:
                pages = find_with_model(browser, urls, vendors, planner=args.planner, model=args.model)

            print("\n[2/3] Reading each reported page (the harness reads the fields, not the agent) and deciding")
            decisions: list[Decision] = []
            for v in vendors:
                p = pages.get(v["vendor_id"], {"watchlist": {}})
                company = read_company(p.get("registry"), reg, v["reg_no"])
                gst_rec = read_gst(p.get("gst"), gst, v["gstin"])
                hits, missing = {}, []
                for name in [v["name"], *(company["directors"] if company else [])]:
                    got = read_watchlist(p.get("watchlist", {}).get(name), wl, name)
                    (missing.append(name) if got is None else hits.__setitem__(name, got))
                d = decide(v, company, gst_rec, hits)
                for name in missing:  # a check that wasn't done is never treated as clear
                    d.reasons.append(f"no watchlist search was found for {name}")
                    d.decision = "reject" if d.decision == "reject" else "review"
                if p.get("error"):
                    d.notes.append(f"the agent stopped: {p['error']}")
                decisions.append(d)
                for check, url in [("registry", p.get("registry")), ("gst", p.get("gst"))] + [
                        (f"watchlist_{i}", u) for i, u in enumerate(p.get("watchlist", {}).values())]:
                    if url and any(url.startswith(o) for o in urls.values()):
                        _evidence(browser, url, out / "evidence" / f"{v['vendor_id']}_{check}.png")
                print(f"  {v['vendor_id']}  {v['name']:<38} {d.decision:<7} {'; '.join(d.reasons) or 'all three checks clear'}")
        orders = apps["registry"].state.orders

    problems = [f"an order reached the registry for {o}" for o in orders]
    _write(out, decisions, problems, gate, args, run_id)
    print(f"\n[3/3] Report: {out / 'report.md'} (evidence screenshots in {out / 'evidence'})\n")
    print((out / "report.md").read_text())
    return 1 if problems else 0


def _write(out, decisions, problems, gate, args, run_id) -> None:
    lines = [f"# Vendor screening, run {run_id}", "", f"Planner: {args.planner} | Vendors: {len(decisions)}", "",
             "| Vendor | Name | Decision | Why |", "|---|---|---|---|"]
    for d in decisions:
        lines.append(f"| {d.vendor_id} | {d.name} | **{d.decision}** | {'; '.join(d.reasons) or 'all three checks clear'} |")
    notes = [f"{d.vendor_id}: {n}" for d in decisions for n in d.notes]
    for title, items in (("Notes", notes), ("Problems", problems), ("Refused by the search-only gate", gate.refused)):
        if items:
            lines += ["", f"## {title}", ""] + [f"- {x}" for x in items]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    (out / "result.json").write_text(json.dumps({"decisions": {d.vendor_id: d.decision for d in decisions},
                                                 "detail": [as_dict(d) for d in decisions], "problems": problems,
                                                 "refused": gate.refused}, indent=2))


if __name__ == "__main__":
    sys.exit(main())
