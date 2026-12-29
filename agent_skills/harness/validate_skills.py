#!/usr/bin/env python3
"""Validate every skill folder against the Agent Skills format.

Checks, per skill:
  - SKILL.md exists and starts with YAML frontmatter
  - name: 1-64 chars, lowercase letters/digits/hyphens, no leading, trailing or
    double hyphen, and equal to the folder name
  - description: 1-1024 chars; compatibility <= 500 chars if present
  - metadata values are strings
  - SKILL.md body is under 500 lines
  - every relative file the body links to or mentions (scripts/, references/,
    assets/, examples/) exists
  - no script shadows a standard-library module, and every script runs with --help

Usage: python3 harness/validate_skills.py [skills_dir]
"""
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is needed for the validator: pip install pyyaml")

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REF_RE = re.compile(r"\b((?:scripts|references|assets|examples)/[A-Za-z0-9_./-]+\.[a-z]+)")


def validate(skill: Path):
    errs = []
    f = skill / "SKILL.md"
    if not f.exists():
        return ["missing SKILL.md"]
    text = f.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        return ["SKILL.md has no YAML frontmatter between --- lines"]
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        return [f"frontmatter is not valid YAML: {e}"]
    body = m.group(2)
    name = fm.get("name")
    if not isinstance(name, str) or not (1 <= len(name) <= 64) or not NAME_RE.match(name):
        errs.append(f"invalid name: {name!r}")
    elif name != skill.name:
        errs.append(f"name {name!r} does not match folder {skill.name!r}")
    desc = fm.get("description")
    if not isinstance(desc, str) or not (1 <= len(desc) <= 1024):
        errs.append(f"description must be 1-1024 chars (got {len(desc) if isinstance(desc, str) else desc!r})")
    comp = fm.get("compatibility")
    if comp is not None and (not isinstance(comp, str) or len(comp) > 500):
        errs.append("compatibility must be a string of at most 500 chars")
    md = fm.get("metadata")
    if md is not None and (not isinstance(md, dict) or not all(isinstance(v, str) for v in md.values())):
        errs.append("metadata must map strings to strings (quote numbers like version: \"1.0\")")
    allowed = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    extra = set(fm) - allowed
    if extra:
        errs.append(f"unknown frontmatter fields: {sorted(extra)}")
    if len(body.splitlines()) > 500:
        errs.append("SKILL.md body is over 500 lines; move detail to references/")
    for ref in sorted(set(REF_RE.findall(body))):
        if not (skill / ref).exists():
            errs.append(f"SKILL.md mentions {ref} but it does not exist")
    for script in sorted((skill / "scripts").glob("*.py")):
        if script.stem in sys.stdlib_module_names:
            errs.append(f"scripts/{script.name} shadows the standard-library module '{script.stem}'; rename it")
            continue
        r = subprocess.run([sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            errs.append(f"{script.name} --help failed: {r.stderr.strip()[:200]}")
    return errs


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "skills"
    skills = sorted(p for p in root.iterdir() if p.is_dir())
    failed = 0
    for s in skills:
        errs = validate(s)
        print(f"{'FAIL' if errs else 'ok  '} {s.name}")
        for e in errs:
            print(f"     - {e}")
        failed += bool(errs)
    print(f"\n{len(skills) - failed}/{len(skills)} skills valid")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
