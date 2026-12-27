"""Append-only audit trail: one JSON line per browser action, approval decision and blocked request.

Enterprises deploying computer use agents need to answer "what exactly did the agent do, and who
approved it?" after the fact. This log is that answer, and the QA demo also turns it into repro steps.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class AuditLog:
    def __init__(self, path: Path | None) -> None:
        self.path = Path(path) if path else None
        self.records: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("")

    def _write(self, record: dict[str, Any]) -> None:
        record = {"ts": round(time.time(), 3), **record}
        with self._lock:
            self.records.append(record)
            if self.path:
                with self.path.open("a") as f:
                    f.write(json.dumps(record, default=str) + "\n")

    def call(self, call_id: str | None, member: str, input: Any, *, ok: bool, ms: int, url: str, error: str | None = None) -> None:
        rec = {"kind": "action", "call_id": call_id, "member": member, "input": input, "ok": ok, "ms": ms, "url": url}
        if error:
            rec["error"] = error
        self._write(rec)

    def approval(self, member: str, summary: str, decision: str, approver: str) -> None:
        self._write({"kind": "approval", "member": member, "summary": summary, "decision": decision, "approver": approver})

    def event(self, kind: str, **fields: Any) -> None:
        self._write({"kind": kind, **fields})

    def actions(self) -> list[dict[str, Any]]:
        return [r for r in self.records if r["kind"] == "action"]
