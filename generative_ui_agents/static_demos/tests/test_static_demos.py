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
    assert index.count("See the code") == 5 and "Start with the roadmap planner" in index


def test_other_themes_section_links_code_and_scores_and_the_site_stays_small():
    index = (HERE / "index.html").read_text(encoding="utf-8")
    assert "The other four themes" in index
    for folder in ("voice_agents", "computer_use_agents", "image_video_agents", "agent_skills"):
        assert f"/tree/main/{folder}" in index, folder
    for img in (HERE / "img" / "themes").iterdir():
        assert f"img/themes/{img.name}" in index, img.name
    assert index.count('class="score"') == 8
    total = sum(p.stat().st_size for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    assert total < 15_000_000, total
