"""Offline tests: a synthetic retro board photo + team list + a saved reading. No API key needed."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from board_agent.actions import (AMBIGUOUS, CHECK_DATE, NEEDS_DATE, NEEDS_OWNER, READY, build_actions,  # noqa: E402
                                 jaccard, load_rules, load_team, parse_due, process_board, resolve_owner, score)
from board_agent.notes_pixels import find_notes  # noqa: E402
from board_agent.report import write_reports  # noqa: E402
from board_agent.schemas import Note  # noqa: E402
from board_agent.vision import MockVision  # noqa: E402

S = ROOT / "samples"
RULES = load_rules(ROOT / "rules" / "board_rules.json")
TEAM = load_team(S / "team.csv")
MEETING = date(2026, 12, 22)
HOL = {date.fromisoformat(h) for h in RULES["holidays"]}


@pytest.fixture(scope="session", autouse=True)
def sample_data():
    if not (S / "retro_board.jpg").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_board.py")], check=True)


@pytest.fixture(scope="session")
def result():
    return process_board(S / "retro_board.jpg", TEAM, MEETING, MockVision(S / "mock_readings.json"), RULES)


def test_matches_truth(result):
    s = score(result, S / "ground_truth.json")
    assert s == {"actions_found": "5/5", "extra_actions": 0, "status_accuracy": 1.0, "owner_accuracy": 1.0,
                 "due_accuracy": 1.0, "unread_notes_flagged": True}


def test_pixels_count_every_note():
    blobs = find_notes(S / "retro_board.jpg", RULES["sticky_colours"], RULES["colour_tolerance"],
                       RULES["min_note_area_px"])
    assert len(blobs) == 15 and {b.colour for b in blobs} == {"green", "pink", "yellow", "blue"}


def test_unread_note_is_located(result):
    assert result.coverage["To improve"] == (4, 5)
    assert len(result.unread) == 1 and result.unread[0][0] == "To improve"


def test_owner_resolution():
    assert [p.name for p in resolve_owner("PK", TEAM)] == ["Priya Kumar"]
    assert [p.name for p in resolve_owner("anil", TEAM)] == ["Anil Mehta"]
    assert len(resolve_owner("RK", TEAM)) == 2
    assert resolve_owner("Zoe", TEAM) == []


def test_due_dates():
    assert parse_due("Fri", MEETING, HOL)[0] == date(2026, 12, 24)        # Fri 25 Dec is a holiday: earlier
    assert parse_due("next week", MEETING, HOL)[0] == date(2026, 12, 31)  # Fri 1 Jan is a holiday: earlier
    d, notes, confirm = parse_due("9 Jan", MEETING, HOL)
    assert d == date(2027, 1, 9) and confirm and "Saturday" in notes[0]   # written dates are not moved
    assert parse_due("Jan 15", MEETING, HOL)[0] == date(2027, 1, 15)
    assert parse_due("soonish", MEETING, HOL)[2] is True


def test_duplicates_merge_and_status_rules():
    assert jaccard("Write on-call runbook", "Runbook for on-call!!") >= RULES["duplicate_jaccard"]
    notes = [Note(column="Actions", text="Update pricing page", owner_text="Dev"),
             Note(column="Actions", text="Ship it", owner_text="Zoe", due_text="Fri"),
             Note(column="Actions", text="Order team lunch", owner_text="SQ", due_text="26 Jan")]
    st = {a.summary: a.status for a in build_actions(notes, TEAM, MEETING, RULES)}
    assert st == {"Update pricing page": NEEDS_DATE, "Ship it": NEEDS_OWNER, "Order team lunch": CHECK_DATE}


def test_reports(result, tmp_path):
    paths = write_reports(result, S / "retro_board.jpg", MEETING, tmp_path)
    rows = list(csv.DictReader(paths["tickets"].open()))
    assert {r["status"] for r in rows} == {READY, NEEDS_OWNER, AMBIGUOUS}
    assert next(r for r in rows if r["item_id"] == "A1")["assignee_email"] == "priya.kumar@example.com"
    text = paths["summary"].read_text()
    assert "were not read" in text and "Rahul Kapoor or Ritu Krishnan" in text
    assert paths["board"].exists()


def test_deepseek_request_shape(monkeypatch):
    from openai import OpenAI
    try:  # newer openai SDKs ship their HTTP layer as httpx2
        import httpx2 as httpx
    except ImportError:
        import httpx

    from board_agent.vision import ChatVision, default_live_vision

    seen = {}
    fixture = json.loads((S / "mock_readings.json").read_text())["retro_board.jpg"]

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(fixture)}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 900, "total_tokens": 2100}})

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    v = default_live_vision()
    assert isinstance(v, ChatVision) and v.model == "deepseek-flash"
    v.llm.client = OpenAI(base_url="https://example.invalid/v1", api_key="test",
                          http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    call = v.assess(S / "retro_board.jpg", "Team retro board photographed on 22 Dec 2026.")
    body = seen["body"]
    assert body["response_format"] == {"type": "json_object"} and body["thinking"] == {"type": "disabled"}
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "Do not convert dates" in body["messages"][0]["content"]
    assert len(call.assessment.notes) == 14
    assert call.cost_usd == pytest.approx((1200 * 0.30 + 900 * 1.20) / 1e6)
