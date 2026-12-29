"""The shared voicekit module (copied from voice_agents/shared): spoken numbers, corrections, paraphrases, who's speaking."""

import subprocess
import sys
from datetime import date
from pathlib import Path

from app.voicekit import day_mentioned, past_day_mentioned, prepare, third_party, turn_act

VOICE = Path(__file__).resolve().parents[2]


def test_copy_matches_shared_file():
    if (VOICE / "tools" / "sync_shared.py").exists():
        r = subprocess.run([sys.executable, str(VOICE / "tools" / "sync_shared.py"), "--check"], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


def test_numbers_and_corrections():
    assert prepare("one and a half kilos") == "1.5 kilos"
    assert prepare("eighteen thousand six hundred") == "18600" and prepare("two and a half thousand") == "2500"
    assert prepare("order O D five five one zero two") == "order OD55102" and prepare("E one zero four two") == "E1042"
    assert prepare("nineteen fifty nine") == "1959" and prepare("four double zero zero zero one") == "400001"
    assert prepare("born 1978, no sorry 1987") == "born 1987" and prepare("subah, nahi nahi, shaam ko") == "shaam ko"
    assert prepare("no one hurt") == "no one hurt"          # a lone "one" stays a word


def test_paraphrases_and_times():
    assert "reschedule" in prepare("can I postpone my appointment?") and "unresponsive" in prepare("my mother blacked out")
    assert "2 pm" in prepare("call after lunch") and "7 pm" in prepare("in the evening around 7")


def test_who_and_what():
    assert third_party("I'm Meera, Arun's manager") == "manager" and third_party("you have the wrong number") == "wrong_number"
    assert third_party("my son Aarav has a fever") is None
    assert "abandon" in turn_act("oh, then never mind") and "question" in turn_act("will my premium go up?")
    today = date(2026, 12, 29)
    assert day_mentioned("move it to Thursday", today) == date(2026, 12, 31)
    assert past_day_mentioned("it happened on Sunday", today) == date(2026, 12, 27)
