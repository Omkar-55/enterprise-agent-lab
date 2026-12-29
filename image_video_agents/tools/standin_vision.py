"""A local stand-in for an OpenAI-compatible vision model, to test the image and video evals' model mode
without a key or any spend.

    python tools/standin_vision.py --port 8791 --mode schema

Modes (one per server, or switched with POST /__mode {"mode": ...}):
    schema    answers with the smallest JSON object that fits the schema in the request's system prompt
              (empty strings, false, 0, empty lists, the first enum value): a well-formed but useless answer
    garbage   a reply that isn't JSON at all
    wrong     valid JSON of the wrong shape ({"answer": "OK"})
    slow:N    waits N seconds before answering (set the caller's LLM_TIMEOUT below N to get a timeout)
    500       a server error
It counts calls and images (GET /__stats).
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def minimal(schema: dict):
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "null")
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        props = schema.get("properties", {})
        return {k: minimal(v) for k, v in props.items() if k in schema.get("required", props)}
    return {"string": "", "integer": 0, "number": 0, "boolean": False, "array": [], "null": None}.get(t, "")


class State:
    def __init__(self, mode="schema"):
        self.mode, self.calls, self.images = mode, 0, 0
        self.lock = threading.Lock()


def make_handler(state: State):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.endswith("/__stats"):
                return self._send(200, {"calls": state.calls, "images": state.images, "mode": state.mode})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path.endswith("/__mode"):
                state.mode = body["mode"]
                return self._send(200, {"mode": state.mode})
            if not self.path.endswith("/chat/completions"):
                return self._send(404, {"error": "not found"})
            msgs = body.get("messages", [])
            imgs = sum(1 for m in msgs if isinstance(m.get("content"), list)
                       for c in m["content"] if c.get("type") == "image_url")
            with state.lock:
                state.calls += 1
                state.images += imgs
            mode = state.mode
            if mode.startswith("slow:"):
                time.sleep(float(mode.split(":")[1]))
                mode = "schema"
            if mode == "500":
                return self._send(500, {"error": {"message": "stand-in server error"}})
            if mode == "garbage":
                content = "Sorry, I can't help with that image."
            elif mode == "wrong":
                content = json.dumps({"answer": "OK"})
            else:
                system = next((m["content"] for m in msgs if m.get("role") == "system"), "")
                m = re.search(r"It must match this JSON schema:\s*(\{.*\})\s*$", system, re.S)
                content = json.dumps(minimal(json.loads(m.group(1)))) if m else "{}"
            self._send(200, {"id": "standin", "object": "chat.completion", "created": int(time.time()),
                             "model": body.get("model", "standin"),
                             "choices": [{"index": 0, "finish_reason": "stop",
                                          "message": {"role": "assistant", "content": content}}],
                             "usage": {"prompt_tokens": 1000 * max(1, imgs), "completion_tokens": 50,
                                       "total_tokens": 1000 * max(1, imgs) + 50}})
    return H


def serve(port: int = 0, mode: str = "schema"):
    """Start in a background thread; returns (server, state, base_url)."""
    state = State(mode)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state, f"http://127.0.0.1:{srv.server_address[1]}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--mode", default="schema")
    a = ap.parse_args()
    srv, _, url = serve(a.port, a.mode)
    print(f"stand-in vision model at {url} (mode {a.mode}); Ctrl-C to stop")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()
