"""First-run check for the live run: says in plain words what is missing and what to type. Installs nothing.

    python tools/live_run/live_run.py --check

It looks at four things: the Python version, the packages each chosen theme needs, the key file, and (with
--check only) whether the provider accepts the key, using the provider's free account endpoint, not a model call.
Standard library only, so it runs before anything is installed.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import sysconfig
from dataclasses import dataclass, field
from pathlib import Path

MIN_PYTHON = (3, 11)

# Python module -> the package name pip knows it by
PIP_NAME = {"yaml": "pyyaml", "dotenv": "python-dotenv", "a2ui": "a2ui-core", "PIL": "Pillow",
            "multipart": "python-multipart"}

# What each theme's eval commands import. Kept in step with each theme's requirements files.
THEME_NEEDS = {
    "voice": ["openai", "yaml", "dotenv"],
    "generative_ui": ["openai", "dotenv", "fastapi", "httpx", "a2ui"],
    "skills": ["yaml"],
    "image_video": ["openai", "dotenv", "pydantic", "PIL", "numpy"],
    "computer_use": ["openai", "anthropic", "playwright", "fastapi", "uvicorn", "jinja2", "multipart", "httpx",
                     "pydantic", "pypdf", "yaml", "PIL"],
}
THEME_LABEL = {"voice": "Voice", "generative_ui": "Generative UI", "skills": "Agent skills",
               "image_video": "Image and video", "computer_use": "Computer use"}
THEME_FOLDER = {"voice": "voice_agents", "generative_ui": "generative_ui_agents", "skills": "agent_skills",
                "image_video": "image_video_agents", "computer_use": "computer_use_agents"}
KEY_NAMES = {"openrouter": ("OPENROUTER_API_KEY", "sk-or-", "OpenRouter", "https://openrouter.ai/keys"),
             "deepseek": ("DEEPSEEK_API_KEY", "sk-", "DeepSeek", "https://platform.deepseek.com/api_keys")}


@dataclass
class Line:
    ok: bool
    text: str
    detail: str = ""
    unsure: bool = False   # couldn't tell (no network); not counted as a problem


@dataclass
class Report:
    lines: list[Line] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)   # what to type, in order
    blocked: bool = False                            # nothing can run until this is fixed
    missing_themes: list[str] = field(default_factory=list)
    provider: str | None = None
    key: str = ""

    @property
    def ready(self) -> bool:
        return not self.blocked and not self.missing_themes and all(l.ok or l.unsure for l in self.lines)

    def text(self, title: str = "First-run check") -> str:
        out = [title, ""]
        for l in self.lines:
            out.append(f"  [{'ok' if l.ok else 'not checked' if l.unsure else 'needs fixing'}] {l.text}")
            if l.detail:
                out.append(f"      {l.detail}")
        if self.steps:
            out += ["", "What to type:"]
            for i, s in enumerate(self.steps, 1):
                first, *rest = s.split("\n")
                out.append(f"  {i}. {first}")
                out += [f"     {r}" for r in rest]
        else:
            out += ["", "Everything the run needs is here."]
        out += ["", "Nothing was installed or changed."]
        return "\n".join(out)


def python_command() -> str:
    """What the person should type to run this same Python."""
    for name in ("python", "python3", "py"):
        found = shutil.which(name)
        # same folder, not just the same binary: a virtual environment's python links to the system one
        if found and Path(found).parent.resolve() == Path(sys.executable).parent.resolve():
            return name
    exe = sys.executable
    return f'"{exe}"' if " " in exe else exe


def externally_managed() -> bool:
    """macOS Homebrew and some Linux Pythons refuse pip installs outside a virtual environment (PEP 668)."""
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return False   # already in a virtual environment
    return (Path(sysconfig.get_paths()["stdlib"]) / "EXTERNALLY-MANAGED").exists()


def read_env(env_file: Path) -> dict:
    values = {}
    for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def playwright_browser_installed() -> bool:
    custom = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    homes = [Path(custom)] if custom and custom != "0" else []
    home = Path.home()
    homes += [home / ".cache" / "ms-playwright", home / "Library" / "Caches" / "ms-playwright",
              Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / "ms-playwright"]
    return any(h.is_dir() and any(p.name.startswith("chromium") for p in h.iterdir()) for h in homes)


def check(repo: Path, here: Path, env_file: Path, themes: list[str], provider: str | None = None,
          packages: bool = True, package_themes: list[str] | None = None, find_spec=importlib.util.find_spec, version=sys.version_info,
          managed: bool | None = None, online=None) -> Report:
    """`online(provider, key)` returns None if the key was accepted, or a sentence saying what went wrong."""
    r = Report()
    py = python_command()
    win = os.name == "nt"
    at_repo = Path.cwd().resolve() == repo.resolve()
    rel = lambda p: str(p.relative_to(repo)) if p.is_relative_to(repo) else str(p)  # noqa: E731
    if not at_repo:
        r.steps.append(f'cd "{repo}"' if " " in str(repo) else f"cd {repo}")

    # 1. Python
    v = ".".join(map(str, tuple(version)[:3]))
    if tuple(version)[:2] < MIN_PYTHON:
        r.blocked = True
        r.lines.append(Line(False, f"Python {v}: the demos need Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer.",
                            "Install a newer Python from https://www.python.org/downloads/ and open a new terminal."))
        r.steps.append("Install Python 3.12 from https://www.python.org/downloads/, open a new terminal, then run this "
                       "check again with the new Python (on Windows: py -3.12 tools\\live_run\\live_run.py --check; "
                       "on a Mac: python3.12 tools/live_run/live_run.py --check).")
        return r   # package and key advice would be for the wrong Python
    r.lines.append(Line(True, f"Python {v} ({MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is needed)."))

    # 2. Folder: the theme folders are where the runner expects them
    gone = [THEME_LABEL[t] for t in themes if not (repo / THEME_FOLDER[t]).is_dir()]
    if gone:
        r.lines.append(Line(False, f"Can't find {', '.join(gone)} in {repo}.",
                            "Download the whole repository (git clone, or Code > Download ZIP on GitHub), not one folder."))

    # 3. Packages
    if packages:
        missing: dict[str, list[str]] = {}
        for t in (themes if package_themes is None else [t for t in themes if t in package_themes]):
            gaps = [m for m in THEME_NEEDS[t] if find_spec(m) is None]
            if gaps:
                missing[t] = gaps
        if "a2ui" not in sum(missing.values(), []) and "generative_ui" in themes and find_spec("a2ui") is not None:
            try:
                from importlib.metadata import version as dist_version
                got = dist_version("a2ui-core")
                if got != "0.10.0":
                    missing.setdefault("generative_ui", []).append("a2ui")
                    r.lines.append(Line(False, f"a2ui-core {got} is installed; the generative UI demos are pinned to 0.10.0."))
            except Exception:
                pass
        cu = "computer_use" in themes
        if missing:
            names = sorted({PIP_NAME.get(m, m) for ms in missing.values() for m in ms}, key=str.lower)
            who = ", ".join(THEME_LABEL[t] for t in missing)
            r.missing_themes = list(missing)
            r.lines.append(Line(False, f"{len(names)} package{'s' if len(names) > 1 else ''} missing: {', '.join(names)}.",
                                f"Without {'them' if len(names) > 1 else 'it'}, these won't run: {who}."
                                + (" The rest still can." if len(missing) < len(themes) else "")))
            req = "tools\\live_run\\requirements.txt" if win else "tools/live_run/requirements.txt"
            if managed if managed is not None else externally_managed():
                act = ".venv\\Scripts\\activate" if win else "source .venv/bin/activate"
                r.steps.append(f"{py} -m venv .venv\n{act}\n"
                               "(This Python won't install packages for everyone, so they go in a folder of their own, "
                               ".venv. Type the second line again whenever you open a new terminal.)")
                py_after = "python"
            else:
                py_after = py
            cmd = f"{py_after} -m pip install -r {req}"
            if cu and "computer_use" in missing:
                cmd += f"\n{py_after} -m pip install -r " + ("tools\\live_run\\requirements-computer-use.txt" if win
                                                           else "tools/live_run/requirements-computer-use.txt")
            r.steps.append(cmd)
        else:
            r.lines.append(Line(True, "Packages: everything the chosen themes need is installed."))
        if cu and "computer_use" not in missing and not playwright_browser_installed():
            r.lines.append(Line(False, "Computer use needs Playwright's browser, which isn't downloaded yet."))
            r.steps.append(f"{py} -m playwright install chromium")

    # 4. Key
    shown = rel(env_file)
    env_vals = read_env(env_file) if env_file.exists() else {}
    order = [provider] if provider else ["openrouter", "deepseek"]
    found = None
    for p in order:
        name = KEY_NAMES[p][0]
        k = env_vals.get(name) or os.environ.get(name)
        if k:
            found = (p, k, "the file" if env_vals.get(name) else f"the {name} setting in this terminal")
            break
    if found:
        p, k, where = found
        name, prefix, label, url = KEY_NAMES[p]
        r.provider, r.key = p, k
        if not k.startswith(prefix) or len(k) < 20 or any(c.isspace() for c in k):
            r.lines.append(Line(False, f"The {label} key in {where} doesn't look right (it should start with {prefix} "
                                       "and have no spaces).", f"Copy it again from {url}."))
            r.steps.append(f"Open {shown} in a text editor and paste the key again after {name}=")
        elif online:
            problem = online(p, k)
            if problem and problem.startswith("couldn't reach"):
                r.lines.append(Line(False, f"{label} key found (not shown), but I {problem}", unsure=True))
            elif problem:
                r.lines.append(Line(False, f"{label} key found (not shown), but {problem}"))
                if "refused" in problem:
                    r.steps.append(f"Copy the key again from {url}, open {shown} in a text editor and paste it after {name}=")
            else:
                r.lines.append(Line(True, f"{label} key found (not shown) and {label} accepted it. Checking cost nothing."))
        else:
            r.lines.append(Line(True, f"{label} key found in {where} (not shown)."))
    else:
        r.blocked = True
        want = KEY_NAMES[provider][0] if provider else "OPENROUTER_API_KEY"
        label, url = (KEY_NAMES[provider][2], KEY_NAMES[provider][3]) if provider else ("OpenRouter", "https://openrouter.ai/keys")
        if not env_file.exists():
            r.lines.append(Line(False, f"No key yet: {shown} doesn't exist."))
            example = env_file.with_name(".env.example")
            src, dst = rel(example), shown
            r.steps.append((f"copy {src} {dst}" if win else f"cp {src} {dst}") +
                           f"\nThen open {shown} in a text editor (it starts with a dot, so it may be hidden: on a "
                           f"Mac press Cmd+Shift+. in Finder to see it) and paste your {label} key after {want}= "
                           f"({url}). A DeepSeek key works too, after DEEPSEEK_API_KEY=.")
        else:
            r.lines.append(Line(False, f"No key yet: {shown} has no key in it."))
            r.steps.append(f"Open {shown} in a text editor and paste your {label} key after {want}= ({url}), then save it.")

    if r.steps:
        runner = "tools\\live_run\\live_run.py" if win else "tools/live_run/live_run.py"
        again = "python" if any(".venv" in s for s in r.steps) else py
        r.steps.append(f"{again} {runner} --check   (to check again)")
    return r
