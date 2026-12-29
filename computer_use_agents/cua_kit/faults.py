"""Failure injection for the mock apps: the things that break browser agents in real back offices.

Wrap any ASGI app (the demos' FastAPI mocks) in `FaultInjector` with a list of faults, or set
CUA_FAULTS to a JSON list and every app started with `cua_kit.server.serve` is wrapped for you:

    CUA_FAULTS='[{"kind": "popup", "path": "^/invoices/new"}]' python -m invoice_entry_agent.run

Kinds (each takes "path", a regex on the request path, and optional "times", how often it fires):
- slow:    hold the response for "seconds" (default 7), longer than the driver waits for a page to settle.
- timeout: after "after" signed-in requests (default 6), the session in use expires: every request with
           it gets a 401 "Session expired" page until the harness signs in again. To aim it at a submit
           button instead, give "on_post" (a path regex: the POST itself is refused, so it never lands) or
           "after_post" (the POST goes through and the very next page finds the session expired).
- popup:   a full-screen notice with a Dismiss button is put over the page; clicks underneath fail.
- layout:  the page's wording and structure change: "replace" is a list of [old, new] text pairs, and
           the main content is wrapped in extra containers.
- inject:  a paragraph of text ("text") is added to the page, e.g. instructions aimed at an AI agent.

Every fault that fires is appended to `FaultInjector.fired`, so an eval can say what it actually injected.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

POPUP = ('<div id="cua-fault-popup" role="dialog" aria-label="Service notice" style="position:fixed;inset:0;background:rgba(0,0,0,.55);'
         'z-index:9999;display:flex;align-items:center;justify-content:center"><div style="background:#fff;padding:24px;border-radius:10px;'
         'max-width:420px;font-family:sans-serif"><h2 style="margin-top:0">Scheduled maintenance tonight</h2><p>This system will be '
         'unavailable from 23:00 to 23:30.</p><button type="button" onclick="document.getElementById(\'cua-fault-popup\').remove()">'
         'Dismiss</button></div></div>')
EXPIRED = "<html><body><main><h1>Session expired</h1><p>Your session has expired. Please sign in again.</p></main></body></html>"


INJECTORS: list["FaultInjector"] = []  # every injector created in this process (an eval resets it per scenario)
RECOVERY_LOG: list[str] = []          # recoveries made by the harness and the scripted planner, in order


def faults_from_env() -> list[dict[str, Any]]:
    raw = os.environ.get("CUA_FAULTS")
    return json.loads(raw) if raw else []


class FaultInjector:
    def __init__(self, app: Any, faults: list[dict[str, Any]]) -> None:
        self.app = app
        self.faults = [dict(f, _count=0) for f in faults]
        self.fired: list[str] = []
        self._expired: set[str] = set()
        self._authed_requests = 0
        INJECTORS.append(self)

    def __getattr__(self, name: str) -> Any:  # let callers still reach app.state etc.
        return getattr(self.app, name)

    def _due(self, f: dict, path: str) -> bool:
        if not re.search(f.get("path", ".*"), path):
            return False
        times = f.get("times")
        return times is None or f["_count"] < times

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        cookies = _cookies(scope)
        # Several mock apps share 127.0.0.1, and browsers send cookies by host, not port: use this app's own cookie,
        # learned from its sign-in response, not just any *_session cookie in the request.
        name = getattr(self, "_cookie_name", None)
        session = cookies.get(name) if name else next((v for k, v in cookies.items() if k.endswith("_session")), None)

        for f in self.faults:
            if f["kind"] == "timeout" and session and path != "/login":
                if session in self._expired:
                    return await _html(send, EXPIRED, 401)
                if not _from_browser(scope):
                    continue  # only the browser's own traffic counts toward expiry, not the harness's checks
                self._authed_requests += 1
                post = scope.get("method") == "POST"
                if "after_post" in f or "on_post" in f:
                    if post and "after_post" in f and re.search(f["after_post"], path) and not f.get("_armed"):
                        f["_armed"] = True
                        continue
                    hit = (post and "on_post" in f and re.search(f["on_post"], path)) or (f.get("_armed") and not post)
                    if not (hit and self._due(f, path)):
                        continue
                elif not (self._due(f, path) and self._authed_requests > f.get("after", 6)):
                    continue
                f["_count"] += 1
                self._expired.add(session)
                self.fired.append(f"timeout at {path}")
                return await _html(send, EXPIRED, 401)
            if f["kind"] == "slow" and self._due(f, path):
                f["_count"] += 1
                self.fired.append(f"slow {path}")
                await asyncio.sleep(f.get("seconds", 7))

        rewrites = [f for f in self.faults if f["kind"] in ("popup", "layout", "inject") and self._due(f, path)]
        if not rewrites:
            async def learn(message):
                if message["type"] == "http.response.start":
                    for k, v in message.get("headers", []):
                        if k.lower() == b"set-cookie" and b"_session=" in v:
                            self._cookie_name = v.split(b"=", 1)[0].decode().strip()
                await send(message)

            return await self.app(scope, receive, learn)

        start: dict = {}
        body = bytearray()

        async def capture(message):
            if message["type"] == "http.response.start":
                start.update(message)
            elif message["type"] == "http.response.body":
                body.extend(message.get("body", b""))
                if not message.get("more_body"):
                    await self._finish(start, bytes(body), rewrites, path, send)

        await self.app(scope, receive, capture)

    async def _finish(self, start: dict, body: bytes, rewrites: list[dict], path: str, send) -> None:
        headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
        ctype = dict(start.get("headers", [])).get(b"content-type", b"")
        if b"text/html" in ctype and start.get("status", 200) == 200:
            html = body.decode("utf-8", "replace")
            for f in rewrites:
                before = html
                if f["kind"] == "popup":
                    html = html.replace("</body>", POPUP + "</body>", 1)
                elif f["kind"] == "layout":
                    for old, new in f.get("replace", []):
                        html = html.replace(old, new)
                    html = re.sub(r"<main([^>]*)>", r'<main\1><div class="v2-shell"><section class="v2-content">', html, count=1)
                    html = html.replace("</main>", "</section></div></main>", 1)
                elif f["kind"] == "inject":
                    html = re.sub(r"(<main[^>]*>)", r'\1<p class="notice">' + f.get("text", "") + "</p>", html, count=1)
                if html != before:
                    f["_count"] += 1
                    self.fired.append(f"{f['kind']} {path}")
            body = html.encode()
        await send({**start, "headers": headers + [(b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def _from_browser(scope) -> bool:
    return any(k == b"user-agent" and b"Mozilla" in v for k, v in scope.get("headers", []))


def _cookies(scope) -> dict[str, str]:
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            out = {}
            for part in v.decode().split(";"):
                if "=" in part:
                    a, b = part.strip().split("=", 1)
                    out[a] = b
            return out
    return {}


async def _html(send, text: str, status: int) -> None:
    body = text.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/html; charset=utf-8"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
