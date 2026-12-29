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


def test_link_previews_have_a_title_description_and_absolute_image():
    for page in ("index.html", "play.html"):
        html = (HERE / page).read_text(encoding="utf-8")
        for tag in ('property="og:title"', 'property="og:description"', 'name="twitter:card"', 'name="description"'):
            assert tag in html, (page, tag)
        assert 'property="og:image" content="https://' in html, page  # previews need an absolute image URL
    assert (HERE / "img" / "og.png").stat().st_size > 10_000
    index = (HERE / "index.html").read_text(encoding="utf-8")
    assert index.count("See the code") == 4 and "Start with the roadmap planner" in index
