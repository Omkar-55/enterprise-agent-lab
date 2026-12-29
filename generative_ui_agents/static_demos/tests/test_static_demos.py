"""The static site's recordings and its copy of the renderer must match the code as it is today."""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def test_recordings_and_kit_copy_are_up_to_date():
    r = subprocess.run([sys.executable, str(HERE / "build.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_session_plays_and_is_labelled():
    page = (HERE / "play.html").read_text(encoding="utf-8")
    assert "Recorded offline run" in page and "no model, no server" in page
    for f in (HERE / "sessions").glob("*.json"):
        s = json.loads(f.read_text(encoding="utf-8"))
        assert s["steps"] and s["greeting"]
        assert any(m.get("createSurface") for st in s["steps"] for m in st["messages"])
        assert f.stem in (HERE / "player.js").read_text(encoding="utf-8")
