"""The first-run check: plain words, the exact commands, nothing installed, the key never shown."""

import ast
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import first_run_check as frc  # noqa: E402

KEY = "sk-or-v1-SECRET-abcdef0123456789"
THEMES = ["voice", "generative_ui", "skills"]


def repo(tmp_path):
    r = tmp_path / "repo"
    for f in ("voice_agents", "generative_ui_agents", "agent_skills", "computer_use_agents", "tools/live_run"):
        (r / f).mkdir(parents=True)
    (r / "tools/live_run/.env.example").write_text("OPENROUTER_API_KEY=\n")
    return r


def have(*missing):
    return lambda m: None if m in missing else object()


def run_check(tmp_path, env_text=None, missing=(), monkeypatch=None, **kw):
    r = repo(tmp_path)
    env = r / "tools/live_run/.env"
    if env_text is not None:
        env.write_text(env_text)
    if monkeypatch:
        monkeypatch.chdir(r)
        for k in ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY"):
            monkeypatch.delenv(k, raising=False)
    kw.setdefault("managed", False)
    return frc.check(r, r / "tools/live_run", env, kw.pop("themes", THEMES), find_spec=have(*missing), **kw)


def test_a_fresh_laptop_gets_every_step_in_order(tmp_path, monkeypatch):
    rep = run_check(tmp_path, missing=("yaml", "a2ui", "fastapi"), monkeypatch=monkeypatch)
    text = rep.text()
    assert rep.blocked and not rep.ready
    assert "3 packages missing: a2ui-core, fastapi, pyyaml." in text      # the names pip knows
    assert "these won't run: Voice, Generative UI, Agent skills." in text
    assert "-m pip install -r tools/live_run/requirements.txt" in rep.steps[0]
    assert rep.steps[1].startswith("cp tools/live_run/.env.example tools/live_run/.env")
    assert "--check" in rep.steps[-1] and text.endswith("Nothing was installed or changed.")


def test_ready_when_everything_is_there_and_the_key_is_never_shown(tmp_path, monkeypatch):
    rep = run_check(tmp_path, env_text=f"OPENROUTER_API_KEY={KEY}\n", monkeypatch=monkeypatch, online=lambda p, k: None)
    assert rep.ready and not rep.steps and KEY not in rep.text()
    assert "OpenRouter accepted it" in rep.text()


def test_a_refused_or_malformed_key_says_where_to_copy_it_again(tmp_path, monkeypatch):
    rep = run_check(tmp_path, env_text=f"OPENROUTER_API_KEY={KEY}\n", monkeypatch=monkeypatch,
                    online=lambda p, k: "OpenRouter refused it, so it was copied wrong or has been deleted.")
    assert not rep.ready and "https://openrouter.ai/keys" in rep.steps[0] and KEY not in rep.text()
    rep = run_check(tmp_path / "b", env_text="OPENROUTER_API_KEY=paste your key here\n", monkeypatch=monkeypatch)
    assert "doesn't look right" in rep.text() and "paste the key again" in rep.steps[0]


def test_no_network_is_not_counted_as_a_problem(tmp_path, monkeypatch):
    rep = run_check(tmp_path, env_text=f"OPENROUTER_API_KEY={KEY}\n", monkeypatch=monkeypatch,
                    online=lambda p, k: "couldn't reach OpenRouter to check it (no internet, or a firewall).")
    assert rep.ready and "[not checked]" in rep.text()


def test_an_empty_key_file_and_a_deepseek_key(tmp_path, monkeypatch):
    rep = run_check(tmp_path, env_text="OPENROUTER_API_KEY=\n", monkeypatch=monkeypatch)
    assert rep.blocked and "has no key in it" in rep.text()
    rep = run_check(tmp_path / "b", env_text="DEEPSEEK_API_KEY=sk-0123456789abcdef0123\n", monkeypatch=monkeypatch)
    assert rep.ready and rep.provider == "deepseek"


def test_old_python_stops_before_package_advice(tmp_path, monkeypatch):
    rep = run_check(tmp_path, missing=("yaml",), monkeypatch=monkeypatch, version=(3, 9, 6))
    assert rep.blocked and "Python 3.9.6" in rep.text() and "python.org/downloads" in rep.steps[0]
    assert "pip install" not in rep.text()


def test_a_python_that_refuses_pip_gets_a_virtual_environment_first(tmp_path, monkeypatch):
    rep = run_check(tmp_path, missing=("openai",), monkeypatch=monkeypatch, managed=True,
                    env_text=f"OPENROUTER_API_KEY={KEY}\n")
    assert "-m venv .venv" in rep.steps[0] and rep.steps[1] == "python -m pip install -r tools/live_run/requirements.txt"


def test_computer_use_adds_its_packages_and_browser(tmp_path, monkeypatch):
    rep = run_check(tmp_path, missing=("anthropic",), monkeypatch=monkeypatch, themes=THEMES + ["computer_use"],
                    env_text=f"OPENROUTER_API_KEY={KEY}\n")
    assert "requirements-computer-use.txt" in rep.steps[0] and "The rest still can." in rep.text()


def test_from_another_folder_it_says_where_to_go_first(tmp_path, monkeypatch):
    rep = run_check(tmp_path, missing=("yaml",), env_text=f"OPENROUTER_API_KEY={KEY}\n")   # cwd is not the repo
    assert rep.steps[0].startswith("cd ")


def test_the_runner_and_the_check_still_parse_on_old_python():
    # so someone on Python 3.8 to 3.10 gets the plain "install a newer Python" message, not a syntax error
    for f in ("live_run.py", "first_run_check.py"):
        ast.parse((HERE / f).read_text(encoding="utf-8"), feature_version=(3, 8))


def test_the_requirements_file_covers_every_module_the_default_themes_need():
    req = (HERE / "requirements.txt").read_text().lower()
    for t in ("voice", "generative_ui", "skills", "image_video"):
        for m in frc.THEME_NEEDS[t]:
            assert frc.PIP_NAME.get(m, m).lower() in req, m


def test_check_flag_end_to_end_without_a_key(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY")}
    p = subprocess.run([sys.executable, str(HERE / "live_run.py"), "--check", "--env", str(tmp_path / ".env")],
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 1 and "No key yet" in p.stdout and "Nothing was installed" in p.stdout
    p = subprocess.run([sys.executable, str(HERE / "live_run.py"), "--yes", "--env", str(tmp_path / ".env")],
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 1 and p.stdout.startswith("Before the run can start")


def test_estimate_works_before_any_key_is_added(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY")}
    env["no_proxy"] = env["NO_PROXY"] = ""
    env["HTTPS_PROXY"] = env["https_proxy"] = "http://127.0.0.1:9"   # any network call would fail loudly
    p = subprocess.run([sys.executable, str(HERE / "live_run.py"), "--estimate", "--env", str(tmp_path / ".env")],
                       capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "no key yet" in p.stdout and "| **all** |" in p.stdout and "image_video" in p.stdout
    assert "listed price" in p.stdout and "--check says how" in p.stdout
