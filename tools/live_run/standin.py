"""A local stand-in for an OpenAI-compatible provider, for testing the live run without a key or spend.

    python tools/live_run/standin.py --port 8790

It answers /chat/completions with a short reply ("OK", or "{}" when the request asks for JSON, so the
themes' readers parse it and fall back as they would on a useless answer), reports what it would have
charged on /key (like OpenRouter) and a price on /models. Tests make it misbehave by posting a script to
/__script: a list of behaviours used one per chat call, then "ok":

    "429"        rate limited, with Retry-After: 1
    "slow:N"     wait N seconds before answering (longer than the caller's timeout = a timeout)
    "garbage"    a 200 whose body isn't JSON
    "nochoices"  JSON without the choices a chat answer has
    "401"        the key is refused (every call, once set)
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PRICE = (0.30, 1.20)  # USD per 1M tokens, like DeepSeek Flash


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.script: list[str] = []
        self.refuse = False
        self.calls = 0
        self.cost = 0.0
        self.keys_seen: set[str] = set()


def make_handler(state: State):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body, headers: dict | None = None):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.endswith("/key"):
                return self._send(200, {"data": {"usage": round(state.cost, 6), "limit": None}})
            if self.path.endswith("/models"):
                return self._send(200, {"data": [{"id": m, "pricing": {"prompt": str(PRICE[0] / 1e6), "completion": str(PRICE[1] / 1e6)}}
                                                 for m in ("deepseek/deepseek-v4.1-flash", "standin")]})
            if self.path.endswith("/__stats"):
                return self._send(200, {"calls": state.calls, "cost": state.cost, "keys": sorted(state.keys_seen)})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if self.path.endswith("/__script"):
                with state.lock:
                    state.script = list(body.get("script", []))
                    state.refuse = "401" in state.script
                    state.calls, state.cost = 0, 0.0
                return self._send(200, {"ok": True})
            if not self.path.endswith("/chat/completions"):
                return self._send(404, {"error": "not found"})
            with state.lock:
                state.keys_seen.add(self.headers.get("Authorization", "").removeprefix("Bearer ")[:6])
                b = "401" if state.refuse else (state.script.pop(0) if state.script else "ok")
                state.calls += 1
            if b == "401":
                return self._send(401, {"error": {"message": "invalid key"}})
            if b == "429":
                return self._send(429, {"error": {"message": "rate limited"}}, {"Retry-After": "1"})
            if b.startswith("slow:"):
                time.sleep(float(b.split(":")[1]))
            if b == "garbage":
                return self._send(200, b"<html>gateway hiccup</html>")
            if b == "nochoices":
                return self._send(200, {"id": "x", "object": "chat.completion"})
            prompt = json.dumps(body.get("messages", "")) + json.dumps(body.get("tools", ""))  # tool definitions are billed too
            wants_json = "json" in prompt.lower() or "response_format" in body
            text = "{}" if wants_json else "OK"
            usage = {"prompt_tokens": len(prompt) // 4, "completion_tokens": 2, "total_tokens": len(prompt) // 4 + 2}
            with state.lock:
                state.cost += (usage["prompt_tokens"] * PRICE[0] + usage["completion_tokens"] * PRICE[1]) / 1e6
            self._send(200, {"id": "standin", "object": "chat.completion", "model": body.get("model", ""), "usage": usage,
                             "choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": text}}]})
    return H


def serve(port: int = 0) -> tuple[ThreadingHTTPServer, State]:
    state = State()
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    srv, _ = serve(ap.parse_args().port)
    print(f"Stand-in model on http://127.0.0.1:{srv.server_address[1]}/api/v1 (Ctrl-C to stop)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
