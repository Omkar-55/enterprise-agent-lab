"""A stand-in model served over HTTP, so the planner is tested through the real OpenAI client.

The demos' unit tests hand `run_llm_agent` a Python object in place of the client. This server goes one
step further: it speaks the OpenAI chat completions format on a local port, so the request the planner
builds, the JSON it gets back and the client library in between are all the real thing. Only the model's
choices are scripted: `decide(messages, tools)` returns the assistant message for each turn.

    def decide(messages, tools):
        return {"content": "Opening the form.", "tool_calls": [call("navigate", {"url": base + "/new"})]}

    with StandInModel(decide) as srv:
        client = OpenAI(base_url=srv.url, api_key="not-a-real-key")
        run_llm_agent(browser=..., client=client, ...)

`call(name, args)` builds a tool call; pass `raw=` instead of `args` to send arguments that aren't
valid JSON. Usage is reported as about 4 characters a token, so token counts move the way a real
provider's would. Each request is kept in `srv.requests` for the test to inspect.
"""

from __future__ import annotations

import itertools
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

_ids = itertools.count(1)


def call(name: str, args: Any = None, *, raw: str | None = None) -> dict[str, Any]:
    return {"id": f"call_{next(_ids)}", "type": "function",
            "function": {"name": name, "arguments": raw if raw is not None else json.dumps(args if args is not None else {})}}


def last_tool_text(messages: list[dict[str, Any]]) -> str:
    """The newest tool result (what a model would read to decide its next step)."""
    for m in reversed(messages):
        if m.get("role") == "tool":
            return m.get("content") or ""
    return ""


def all_tool_text(messages: list[dict[str, Any]]) -> str:
    return "\n".join(m.get("content") or "" for m in messages if m.get("role") == "tool")


class StandInModel:
    def __init__(self, decide: Callable[[list[dict], list[dict]], dict[str, Any]]) -> None:
        self.decide = decide
        self.requests: list[dict[str, Any]] = []
        self.error: BaseException | None = None
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                outer.requests.append(body)
                try:
                    msg = outer.decide(body.get("messages", []), body.get("tools", []))
                except BaseException as exc:  # surface the test's own mistakes instead of a vague client error
                    outer.error = exc
                    msg = {"content": f"stand-in error: {exc}"}
                msg = {"role": "assistant", "content": msg.get("content", ""), **({"tool_calls": msg["tool_calls"]} if msg.get("tool_calls") else {})}
                sent = len(json.dumps(body.get("messages", []))) + len(json.dumps(body.get("tools", [])))
                out = {"id": f"chatcmpl-{len(outer.requests)}", "object": "chat.completion", "created": 0, "model": body.get("model", "standin"),
                       "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop"}],
                       "usage": {"prompt_tokens": sent // 4, "completion_tokens": len(json.dumps(msg)) // 4,
                                 "total_tokens": sent // 4 + len(json.dumps(msg)) // 4}}
                raw = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def __enter__(self) -> "StandInModel":
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        if self.error and not exc[0]:
            raise self.error
