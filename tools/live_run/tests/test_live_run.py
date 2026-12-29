"""The live runner against a local stand-in model: no key, no spend, no network beyond 127.0.0.1.

Most tests use a small fake repo with the same layout as the real one, so each case is quick and the
theme commands can misbehave on purpose (print the key, hang, fail once). One test runs the real
generative UI and skills evals against the stand-in when LIVE_RUN_INTEGRATION=1.
"""

import json
import os
import subprocess
import sys
import textwrap
import urllib.request
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import standin  # noqa: E402

KEY = "sk-or-test-SECRET-0123456789"

VOICE_RUNNER = '''
import json, os, sys, time, urllib.request
from pathlib import Path
DEMOS: dict[str, list] = {
    "demo_ok": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "demo_leaky": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "demo_flaky": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "demo_hangs": [("calls", ["evals/run_evals.py", "--mode", "mock"], ["evals/run_evals.py", "--mode", "llm"])],
    "demo_rules_only": [("language layer", ["evals/run_nlu.py"], None)],
}
args = sys.argv[1:]
mode, demo = args[args.index("--mode") + 1], args[args.index("--only") + 1]
print(f"[{mode}] {demo} · calls …")
if mode == "llm":
    assert os.environ["LLM_PROVIDER"] == "custom" and os.environ["LLM_API_KEY"]
    req = urllib.request.Request(os.environ["LLM_BASE_URL"] + "/chat/completions", method="POST",
                                 data=json.dumps({"model": "m", "messages": [{"role": "user", "content": "hi"}]}).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["LLM_API_KEY"], "Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5).read()
    if demo == "demo_leaky":
        print("debug: using key " + os.environ["LLM_API_KEY"])
    if demo == "demo_hangs":
        time.sleep(30)
    if demo == "demo_flaky":
        marker = Path(os.environ["FLAKY_MARKER"])
        if not marker.exists():
            marker.write_text("x")
            print("Traceback: connection reset"); sys.exit(1)
    print("     scripted 3/3 call flows passed")
    print("     holdout 2/4 call flows passed")
else:
    assert "LLM_API_KEY" not in os.environ and "OPENROUTER_API_KEY" not in os.environ
    print("     scripted 3/3 call flows passed")
'''

SKILL_EVAL = '''
import os, sys
assert ("--provider" in sys.argv)
prov = sys.argv[sys.argv.index("--provider") + 1]
print("| Case | Baseline checks passed | With skill checks passed | Skill loaded |")
print("|---|---|---|---|")
print("| case_a | 1/4 | 4/4 | 1/1 |" if prov != "mock" else "| case_a | 0/4 | 4/4 | 1/1 |")
print("| case_b | 2/5 | 5/5 | 1/1 |")
'''

TRIGGER_EVAL = '''
print("100 requests. Accuracy 81%; fired when none should 20%; missed the right skill 4%")
'''


def fake_repo(tmp: Path) -> Path:
    v = tmp / "voice_agents"
    (v / "tools").mkdir(parents=True)
    (v / "tools" / "run_all_evals.py").write_text(VOICE_RUNNER)
    for d in ("demo_ok", "demo_leaky", "demo_flaky", "demo_hangs", "demo_rules_only"):
        (v / d / "evals").mkdir(parents=True)
        (v / d / "evals" / "scenarios.yaml").write_text('- id: a\n  turns:\n    - "hello"\n    - "my order"\n')
    s = tmp / "agent_skills" / "harness"
    s.mkdir(parents=True)
    (s / "skill_eval.py").write_text(SKILL_EVAL)
    (s / "trigger_eval.py").write_text(TRIGGER_EVAL)
    (s / "eval_cases.json").write_text(json.dumps([{"id": "case_a"}, {"id": "case_b"}]))
    (s / "trigger_cases.jsonl").write_text("{}\n" * 100)
    return tmp


@pytest.fixture()
def model():
    srv, state = standin.serve(0)
    yield f"http://127.0.0.1:{srv.server_address[1]}/api/v1", state
    srv.shutdown()


def script(base: str, steps: list[str]):
    req = urllib.request.Request(base + "/__script", data=json.dumps({"script": steps}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()


def live(repo: Path, base: str, *args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    env = {**os.environ, "LIVE_RUN_REPO": str(repo), "FLAKY_MARKER": str(repo / "flaky.marker")}
    env.pop("OPENROUTER_API_KEY", None)
    env.pop("DEEPSEEK_API_KEY", None)
    import tempfile
    keys = Path(tempfile.mkdtemp()) / "keys.env"   # never inside the repo
    keys.write_text(f"OPENROUTER_API_KEY={KEY}\n")
    return subprocess.run([sys.executable, str(HERE / "live_run.py"), "--env", str(keys), "--base-url", base,
                           "--call-timeout", "2", *(["--no-preflight"] if repo != HERE.parents[1] else []), *args], capture_output=True, text=True, env=env, timeout=timeout)


def runs_text() -> str:
    return "\n".join(p.read_text(errors="replace") for p in (HERE / "runs").rglob("*") if p.is_file())


@pytest.fixture(autouse=True)
def clean_runs():
    import shutil
    before = set((HERE / "runs").iterdir()) if (HERE / "runs").exists() else set()
    yield
    for p in (HERE / "runs").iterdir() if (HERE / "runs").exists() else []:
        if p not in before:
            shutil.rmtree(p)


def test_estimate_makes_no_model_calls_and_creates_no_run(tmp_path, model):
    base, state = model
    before = set((HERE / "runs").iterdir()) if (HERE / "runs").exists() else set()
    r = live(fake_repo(tmp_path), base, "--themes", "voice", "skills", "--estimate")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "| **all** |" in r.stdout and "OpenRouter's live price" in r.stdout
    assert state.calls == 0
    assert (set((HERE / "runs").iterdir()) if (HERE / "runs").exists() else set()) == before
    assert KEY not in r.stdout + r.stderr


def test_full_run_with_a_rate_limit_a_leaky_theme_a_hang_and_a_resume(tmp_path, model):
    base, state = model
    repo = fake_repo(tmp_path)
    script(base, ["429", "429"])  # the first smoke call is rate limited twice, then answers
    r = live(repo, base, "--themes", "voice", "skills", "--yes", "--cap", "5", "--step-timeout", "4")
    out = r.stdout + r.stderr
    assert r.returncode == 2, out                            # one step failed, one hung
    assert KEY not in out and KEY not in runs_text()          # never printed or saved, even when a theme prints it
    assert KEY[:6] in state.keys_seen                         # but it was passed to the themes
    assert "debug: using key ***" in runs_text()
    rep = next((HERE / "runs").glob("*/report.md")).read_text()
    assert "scripted 3/3 call flows passed" in rep and "holdout 2/4" in rep
    assert "timed out after 4 s" in rep and "**failed**" in rep
    assert "| voice | demo_rules_only | language layer |" in rep and "no model mode" in rep
    assert "checks passed without skills 3/9, with skills 9/9" in rep and "Accuracy 81%" in rep
    assert "--resume" in out

    rid = next((HERE / "runs").glob("*/report.md")).parent.name
    r2 = live(repo, base, "--themes", "voice", "skills", "--yes", "--cap", "5", "--step-timeout", "4", "--resume", rid)
    out2 = r2.stdout + r2.stderr
    assert "Steps to run: 1 of" in out2 or "Steps to run: 2 of" in out2, out2  # only the failed and hung steps again
    state_json = json.loads((HERE / "runs" / rid / "state.json").read_text())
    assert state_json["steps"]["voice/demo_flaky/model"]["status"] == "done"   # passed on the second try
    assert state_json["steps"]["voice/demo_hangs/model"]["status"] == "failed"
    assert KEY not in out2 and KEY not in runs_text()


def test_timeouts_and_malformed_answers_skip_only_that_theme(tmp_path, model):
    base, state = model
    repo = fake_repo(tmp_path)
    # voice smoke: four slow answers (each past the 2 s call timeout) = gives up; skills smoke: a non-JSON body
    script(base, ["slow:3", "slow:3", "slow:3", "slow:3", "garbage"])
    r = live(repo, base, "--themes", "voice", "skills", "--yes", "--cap", "5", timeout=200)
    rep = next((HERE / "runs").glob("*/report.md")).read_text()
    assert "| voice | failed: timed out after 4 tries |" in rep
    assert "| skills | failed: malformed answer: <html>gateway hiccup</html> |" in rep
    assert "skipped: smoke call failed for this theme" in rep
    assert "scripted 3/3 call flows passed" in rep          # rules still ran
    assert r.returncode == 2


def test_a_refused_key_stops_the_whole_run(tmp_path, model):
    base, state = model
    script(base, ["401"])
    r = live(fake_repo(tmp_path), base, "--themes", "voice", "skills", "--yes")
    assert r.returncode == 2 and "The provider refused the key (HTTP 401)" in r.stdout
    assert state.calls == 1 and KEY not in r.stdout


def test_the_cap_stops_before_a_step_that_could_pass_it(tmp_path, model):
    base, state = model
    r = live(fake_repo(tmp_path), base, "--themes", "voice", "--yes", "--cap", "0.0001")
    assert r.returncode == 2
    assert "Stopped before voice/smoke" in r.stdout or "Stopped before voice/demo_ok/model" in r.stdout
    assert state.calls <= 1


def test_answers_without_choices_count_as_malformed(tmp_path, model):
    base, state = model
    script(base, ["nochoices"])
    live(fake_repo(tmp_path), base, "--themes", "voice", "--yes", "--cap", "5", "--step-timeout", "4")
    rep = next((HERE / "runs").glob("*/report.md")).read_text()
    assert "| voice | failed: malformed answer:" in rep


@pytest.mark.skipif(os.environ.get("LIVE_RUN_INTEGRATION") != "1", reason="set LIVE_RUN_INTEGRATION=1 (needs the themes' requirements)")
def test_real_generative_ui_and_skills_evals_against_the_stand_in(model):
    base, state = model
    repo = HERE.parents[1]
    r = live(repo, base, "--themes", "generative_ui", "skills", "--yes", "--cap", "5", timeout=1800)
    rep = next((HERE / "runs").glob("*/report.md")).read_text()
    assert "model (openrouter / deepseek/deepseek-v4.1-flash)" in rep or "[model" in rep, rep
    assert state.calls > 100 and KEY not in r.stdout + runs_text()
