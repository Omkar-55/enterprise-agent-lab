"""The team bundles in the repository's .claude-plugin/marketplace.json must
stay in step with the skills folder and the README groups, and pass Claude
Code's own validator when it is installed (CI skips that part). Each entry's
source is agent_skills/skills, so its skill paths are relative to that folder."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
MK = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
SKILLS = sorted(p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").exists())
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def test_marketplace_top_level():
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", MK["name"]) and ".." not in MK["name"]
    assert MK["owner"]["name"] and MK["description"]
    reserved_start = ("claude-", "anthropic-", "anthropics-", "cc-plugin-")
    for p in MK["plugins"]:
        assert KEBAB.match(p["name"]) and not p["name"].startswith(reserved_start), p["name"]


def test_entries_point_at_real_skill_folders():
    for p in MK["plugins"]:
        # the skills folder itself is the plugin root: it has no skills/ subfolder,
        # so only the listed skills load
        assert p["source"] == "./agent_skills/skills" and p["description"]
        assert not (REPO / p["source"] / "skills").exists()
        assert len(p["skills"]) == len(set(p["skills"]))
        for s in p["skills"]:
            assert s.startswith("./") and ".." not in s and s.count("/") == 1
            assert (REPO / p["source"] / s / "SKILL.md").exists(), s


def test_every_skill_in_exactly_one_team_bundle_and_in_the_all_bundle():
    team = [p for p in MK["plugins"] if p["name"] != "enterprise-skills-all"]
    counted = sorted(Path(s).name for p in team for s in p["skills"])
    assert counted == SKILLS, "a skill is missing from the team bundles, or listed twice"
    everything = next(p for p in MK["plugins"] if p["name"] == "enterprise-skills-all")
    assert sorted(Path(s).name for s in everything["skills"]) == SKILLS


def test_bundles_match_readme_groups():
    readme = (ROOT / "README.md").read_text()
    groups, cur = {}, None
    for line in readme.splitlines():
        if line.startswith("#"):
            cur = None  # the groups live under "All skills"; other tables link skills too
            continue
        m = re.match(r"^\*\*(.+?)\*\*$", line.strip())
        if m:
            cur = m.group(1)
            continue
        m = re.match(r"^\| \[([a-z0-9-]+)\]\(skills/", line)
        if m and cur:
            groups.setdefault(cur, set()).add(m.group(1))
    bundles = {frozenset(Path(s).name for s in p["skills"]) for p in MK["plugins"] if p["name"] != "enterprise-skills-all"}
    assert bundles == {frozenset(v) for v in groups.values()}


@pytest.mark.skipif(shutil.which("claude") is None, reason="Claude Code CLI not installed")
def test_claude_plugin_validate_passes():
    r = subprocess.run(["claude", "plugin", "validate", str(REPO)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "Validation passed" in r.stdout + r.stderr, r.stdout[-800:] + r.stderr[-400:]
