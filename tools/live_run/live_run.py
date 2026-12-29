#!/usr/bin/env python3
"""Run every theme's evals against a live model with one key, and write one comparison report.

    python tools/live_run/live_run.py --check             # what's missing and what to type; installs nothing
    python tools/live_run/live_run.py --estimate          # what would run, and what it should cost; no calls
    python tools/live_run/live_run.py --cap 5             # smoke calls, then rules and model evals, stops at $5
    python tools/live_run/live_run.py --resume latest     # carry on after a failure or a stop at the cap

The key comes from tools/live_run/.env (OPENROUTER_API_KEY or DEEPSEEK_API_KEY; see .env.example). It is
passed to each theme's own eval command in that command's environment, and is never printed, logged or
written to disk by this runner: logs and the report are scrubbed of it.

What it runs is read from each theme's own eval lists, not copied:
  voice_agents          tools/run_all_evals.py --mode mock|llm --only <demo>      (the DEMOS table in that file)
  generative_ui_agents  <demo>/eval_*.py [--model]                                (the run lines in run_evals.sh)
  agent_skills          harness/skill_eval.py and harness/trigger_eval.py --provider mock|<provider>
  computer_use_agents   python -m cua_kit.first_model_run --planner <provider>    (nine runs, step-capped; the default)
                        python -m <demo>.fault_eval [--planner <provider>]        (--with-computer-use: the full featured set;
                                                                                   --all-demos for every demo)
  image_video_agents    <demo>/evals/run_evals.py [--model]                       (every demo whose eval takes --model)

Spending: before starting it prints a cost range per theme and asks to go ahead (or --yes). It reads what the
key has spent from the provider (OpenRouter's key endpoint, DeepSeek's balance) between steps, and stops before
a step whose high estimate would take the run past --cap. Where the provider doesn't report spend, it counts
the high estimate of every step that ran instead.
"""

from __future__ import annotations

import argparse
import ast
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("LIVE_RUN_REPO", HERE.parents[1]))
sys.path.insert(0, str(HERE))
import first_run_check  # noqa: E402  (standard library only, so it works before anything is installed)
RUNS = HERE / "runs"

PROVIDERS = {
    "openrouter": {"base": "https://openrouter.ai/api/v1", "key": "OPENROUTER_API_KEY", "model": "deepseek/deepseek-v4.1-flash"},
    "deepseek": {"base": "https://api.deepseek.com", "key": "DEEPSEEK_API_KEY", "model": "deepseek-flash"},
}
# USD per 1M tokens (input on a cache miss, output) for DeepSeek Flash, from DeepSeek's pricing page in Dec 2026, as
# the image and video READMEs quote it. For OpenRouter the runner reads the live price from its models list instead.
DEFAULT_PRICE = (0.30, 1.20)
FEATURED_CUA = ["invoice_entry_agent", "access_provisioning_agent", "supplier_price_monitor"]
TINY_PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201d4a3c6"
    "a40000000049454e44ae426082")).decode()


# ---------------------------------------------------------------------------- plan
@dataclass
class Step:
    id: str
    theme: str
    demo: str
    check: str
    mode: str                     # smoke | rules | model
    cwd: str = ""                 # relative to the repo
    argv: list[str] = field(default_factory=list)
    env: dict = field(default_factory=dict)
    calls: tuple[int, int] = (0, 0)
    tokens: tuple[int, int] = (0, 0)   # per call: input, output
    timeout: int = 1800
    vision: bool = False
    needs: list[str] = field(default_factory=list)   # Python modules the theme's command imports
    note: str = ""

    def cost(self, price: tuple[float, float]) -> tuple[float, float]:
        per_call = (self.tokens[0] * price[0] + self.tokens[1] * price[1]) / 1e6
        return self.calls[0] * per_call, self.calls[1] * per_call


def _yaml_turns(folder: Path) -> int:
    """Caller turns in a voice demo's scenario files: each becomes one or more model calls in llm mode."""
    try:
        import yaml  # the voice theme needs it anyway; the regexes below are the fallback

        def walk(o) -> int:
            if isinstance(o, dict):
                return sum(len(v) if k == "turns" and isinstance(v, list) else walk(v) for k, v in o.items())
            return sum(walk(x) for x in o) if isinstance(o, list) else 0
        return sum(walk(yaml.safe_load(f.read_text(encoding="utf-8"))) for f in folder.glob("evals/*.y*ml"))
    except ImportError:
        pass
    n = 0
    for f in folder.glob("evals/*.y*ml"):
        text = f.read_text(encoding="utf-8")
        for inline in re.findall(r"turns:\s*\[(.*)\]", text):            # turns: ["...", "..."]
            n += len(re.findall(r'"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'', inline))
        for block in re.findall(r"turns:[ \t]*\n((?:[ \t]+- .*\n?)+)", text):  # turns:\n  - "..."
            n += len(block.strip().splitlines())
    return n


def voice_steps(provider: str, model_flags: dict) -> list[Step]:
    root = REPO / "voice_agents"
    src = (root / "tools" / "run_all_evals.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    demos = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.AnnAssign)
                 and getattr(n.target, "id", "") == "DEMOS")
    out = []
    for demo, checks in demos.items():
        if not (root / demo).is_dir():
            continue
        turns = _yaml_turns(root / demo) or 30
        has_llm = any(c[2] for c in checks)
        base = dict(theme="voice", demo=demo, check=", ".join(c[0] for c in checks), cwd="voice_agents",
                    needs=["yaml"], timeout=2400)
        out.append(Step(id=f"voice/{demo}/rules", mode="rules", argv=["tools/run_all_evals.py", "--mode", "mock", "--only", demo], **base))
        if has_llm:
            out.append(Step(id=f"voice/{demo}/model", mode="model", needs=["yaml", "openai"],
                            argv=["tools/run_all_evals.py", "--mode", "llm", "--only", demo],
                            env={"LLM_PROVIDER": provider, **model_flags.get("voice", {})},
                            calls=(int(turns * 1.5), turns * 3), tokens=(3000, 150),
                            **{k: v for k, v in base.items() if k != "needs"}))
    return out


def genui_steps(provider: str, model_flags: dict) -> list[Step]:
    root = REPO / "generative_ui_agents"
    out = []
    for m in re.finditer(r"^run (\S+) (\S+) (yes|no)$", (root / "run_evals.sh").read_text(), re.M):
        demo, script, has_model = m.groups()
        cases = sum(len([x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()])
                    for f in (root / demo / "eval").glob("*.jsonl"))
        base = dict(theme="generative_ui", demo=demo, check=script, cwd=f"generative_ui_agents/{demo}",
                    needs=["a2ui", "fastapi", "dotenv"], timeout=1200)
        out.append(Step(id=f"generative_ui/{demo}/rules", mode="rules", argv=[script], **base))
        if has_model == "yes":
            out.append(Step(id=f"generative_ui/{demo}/model", mode="model", argv=[script, "--model"],
                            env={"LLM_PROVIDER": provider, **model_flags.get("generative_ui", {})},
                            calls=(max(1, cases // 2), cases * 2), tokens=(900, 150), **base))
    return out


def skills_steps(provider: str, model_flags: dict) -> list[Step]:
    root = REPO / "agent_skills"
    n_cases = len(json.loads((root / "harness" / "eval_cases.json").read_text(encoding="utf-8")))
    n_trig = len([x for x in (root / "harness" / "trigger_cases.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()])
    flags = model_flags.get("skills_argv", [])
    out = []
    for script, check, calls, tokens in (
            ("harness/skill_eval.py", "skill eval: baseline vs with skills", (n_cases * 5, n_cases * 13), (4000, 500)),
            ("harness/trigger_eval.py", "skill triggering", (n_trig, n_trig * 2), (3500, 40))):
        name = Path(script).stem
        base = dict(theme="skills", demo=name, check=check, cwd="agent_skills", timeout=3600)
        out.append(Step(id=f"skills/{name}/rules", mode="rules", argv=[script, "--provider", "mock"], **base))
        out.append(Step(id=f"skills/{name}/model", mode="model", argv=[script, "--provider", provider, *flags],
                        env=model_flags.get("skills", {}), calls=calls, tokens=tokens, **base))
    return out


CUA_TOKENS = (3130, 200)   # per call, with the history cuts (computer_use_agents/invoice_entry_agent/docs/token_budget.md)


def cua_first_run_step(provider: str, model_flags: dict) -> list[Step]:
    """The nine-run, step-capped sample (cua_kit/first_model_run.py). Its plan and call range are read from that file."""
    f = REPO / "computer_use_agents" / "cua_kit" / "first_model_run.py"
    if not f.exists():
        return []
    tree = ast.parse(f.read_text(encoding="utf-8"))
    consts = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            try:
                consts[n.targets[0].id] = ast.literal_eval(n.value)
            except ValueError:
                pass
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Tuple):   # TOKENS_IN, TOKENS_OUT = 3_100, 200
            try:
                for t, v in zip(n.targets[0].elts, ast.literal_eval(n.value)):
                    consts[t.id] = v
            except (ValueError, TypeError):
                pass
    sample = consts.get("SAMPLE", {})
    runs = sum(1 + len(v) for v in sample.values()) or 9
    lo, hi = consts.get("CALLS_PER_RUN", (50, 120))
    tokens = (consts.get("TOKENS_IN", CUA_TOKENS[0]), consts.get("TOKENS_OUT", CUA_TOKENS[1]))
    return [Step(id="computer_use/first_model_run/model", theme="computer_use", demo="first_model_run",
                 check=f"{runs} runs across {len(sample) or 3} featured demos, each capped at 30 model steps",
                 mode="model", cwd="computer_use_agents",
                 argv=["-m", "cua_kit.first_model_run", "--planner", provider, *model_flags.get("cua_argv", [])],
                 env=model_flags.get("computer_use", {}), calls=(runs * lo, runs * hi), tokens=tokens,
                 needs=["playwright", "anthropic"], timeout=5400, vision=True,
                 note="writes docs/fault_report_sample_model.md in each demo")]


def cua_steps(provider: str, model_flags: dict, all_demos: bool) -> list[Step]:
    root = REPO / "computer_use_agents"
    demos = sorted(p.parent.name for p in root.glob("*/fault_eval.py") if p.parent.name != "cua_kit")
    if not all_demos:
        demos = [d for d in demos if d in FEATURED_CUA]
    out = []
    for demo in demos:
        n = len(re.findall(r'^\s+\("', (root / demo / "fault_eval.py").read_text(encoding="utf-8"), re.M)) or 10
        base = dict(theme="computer_use", demo=demo, check="injected failures", cwd="computer_use_agents",
                    needs=["playwright", "anthropic"], timeout=5400, vision=True)
        out.append(Step(id=f"computer_use/{demo}/rules", mode="rules", argv=["-m", f"{demo}.fault_eval"], **base))
        out.append(Step(id=f"computer_use/{demo}/model", mode="model",
                        argv=["-m", f"{demo}.fault_eval", "--planner", provider, *model_flags.get("cua_argv", [])],
                        env=model_flags.get("computer_use", {}), calls=(n * 40, n * 120), tokens=CUA_TOKENS,
                        note="writes docs/fault_report_model.md in the demo", **{k: v for k, v in base.items()}))
    return out


IMAGE_TOKENS = 1100   # input tokens per image, assumed (a vision model's count for a ~1 MP picture is about 800 to 1,500)


def image_steps(provider: str, model_flags: dict) -> list[Step]:
    """Every image and video demo whose scenario eval takes --model. Calls come from the demo's own
    EVAL_MODEL_CALLS = (low, high), and images from EVAL_MODEL_IMAGES = n where it gives one (else one per call)."""
    root = REPO / "image_video_agents"
    out = []
    for f in sorted(root.glob("*/evals/run_evals.py")):
        src = f.read_text(encoding="utf-8")
        if "--model" not in src:
            continue
        demo = f.parents[1].name
        m = re.search(r"^EVAL_MODEL_CALLS\s*=\s*\((\d+),\s*(\d+)\)", src, re.M)   # the demo's own estimate, if it gives one
        calls = (int(m.group(1)), int(m.group(2))) if m else (30, 90)
        mi = re.search(r"^EVAL_MODEL_IMAGES\s*=\s*(\d+)", src, re.M)
        images = int(mi.group(1)) if mi else calls[1]
        per_call_in = 800 + round(IMAGE_TOKENS * images / max(1, calls[1]))
        base = dict(theme="image_video", demo=demo, check="scenario eval", cwd=f"image_video_agents/{demo}",
                    needs=["PIL"], timeout=2400, vision=True)
        out.append(Step(id=f"image_video/{demo}/rules", mode="rules", argv=["evals/run_evals.py"], **base))
        out.append(Step(id=f"image_video/{demo}/model", mode="model", argv=["evals/run_evals.py", "--model"],
                        env={"LLM_PROVIDER": provider, **model_flags.get("image_video", {})},
                        calls=calls, tokens=(per_call_in, 300), **base))
    return out


def build_plan(provider: str, model: str | None, themes: list[str], all_demos: bool, base_url: str | None,
               full_cua: bool = False) -> list[Step]:
    """Every step, in order. `model` overrides each theme's default model; `base_url` points themes that
    support it at another server (used by the tests' stand-in)."""
    flags: dict = {"voice": {}, "generative_ui": {}, "skills": {}, "computer_use": {}, "image_video": {}}
    if model:
        flags["voice"]["LLM_MODEL"] = flags["generative_ui"]["LLM_MODEL"] = flags["image_video"]["LLM_MODEL"] = model
        flags["skills_argv"] = ["--model", model]
        flags["cua_argv"] = ["--model", model]
    if base_url:
        flags["voice"].update(LLM_PROVIDER="custom", LLM_BASE_URL=base_url)
        flags["generative_ui"]["LLM_BASE_URL"] = base_url
        flags["skills"]["SKILL_EVAL_BASE_URL"] = base_url.rstrip("/") + "/chat/completions"
        flags["computer_use"]["LLM_BASE_URL"] = flags["image_video"]["LLM_BASE_URL"] = base_url
    steps: list[Step] = []
    folders = {"voice": "voice_agents", "generative_ui": "generative_ui_agents", "skills": "agent_skills",
               "computer_use": "computer_use_agents", "image_video": "image_video_agents"}
    for t in themes:
        if not (REPO / folders[t]).is_dir():
            continue
        steps.append(Step(id=f"{t}/smoke", theme=t, demo="-", check="one call with the theme's model", mode="smoke",
                          calls=(1, 1), tokens=(400 if t in ("computer_use", "image_video") else 40, 5),
                          vision=t in ("computer_use", "image_video"), timeout=60))
        if t == "voice":
            steps += voice_steps(provider, flags)
        elif t == "generative_ui":
            steps += genui_steps(provider, flags)
        elif t == "skills":
            steps += skills_steps(provider, flags)
        elif t == "computer_use":
            first = [] if (full_cua or all_demos) else cua_first_run_step(provider, flags)
            steps += first or cua_steps(provider, flags, all_demos)
        elif t == "image_video":
            steps += image_steps(provider, flags)
    return steps


NOT_COVERED_WHY = {
    "image_video": "None of the image and video demos in this copy has an eval that takes --model, so only the smoke "
                   "call runs. (Update the repository: all 17 have one now.)",
}


def not_covered(themes: list[str], steps: list[Step]) -> dict[str, str]:
    have = {s.theme for s in steps if s.mode == "model"}
    return {t: why for t, why in NOT_COVERED_WHY.items() if t in themes and t not in have}


# ---------------------------------------------------------------------------- calls
class Http:
    def __init__(self, base: str, key: str, timeout: float = 30):
        self.base, self.key, self.timeout = base.rstrip("/"), key, timeout

    def _req(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json", "X-Title": "enterprise-agent-lab live run"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            raw = r.read()
        try:
            return json.loads(raw)
        except ValueError:
            raise MalformedAnswer(raw[:120].decode(errors="replace")) from None

    def call(self, method: str, path: str, body: dict | None = None, tries: int = 4) -> dict:
        """Retries rate limits (honouring Retry-After), server errors and timeouts; not auth errors."""
        last = ""
        for attempt in range(tries):
            try:
                return self._req(method, path, body)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise AuthError(f"HTTP {e.code}") from None
                last = f"HTTP {e.code}"
                if e.code not in (408, 409, 429, 500, 502, 503, 504):
                    raise CallError(last) from None
                wait = float(e.headers.get("Retry-After") or 2 ** attempt)
                time.sleep(min(wait, 20))
            except (TimeoutError, urllib.error.URLError) as e:
                last = "timed out" if "timed out" in str(e) or isinstance(e, TimeoutError) else f"connection failed ({type(e).__name__})"
                time.sleep(min(2 ** attempt, 8))
        raise CallError(f"{last} after {tries} tries")


class AuthError(Exception):
    pass


class CallError(Exception):
    pass


class MalformedAnswer(Exception):
    pass


def smoke(http: Http, model: str, vision: bool) -> str:
    content: list | str = "Reply with the single word OK."
    if vision:
        content = [{"type": "text", "text": "This is a 1-pixel test image. Reply with the single word OK."},
                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + TINY_PNG}}]
    data = http.call("POST", "/chat/completions", {"model": model, "messages": [{"role": "user", "content": content}],
                                                   "max_tokens": 5, "temperature": 0})
    try:
        text = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise MalformedAnswer(str(data)[:120]) from None
    return text.strip()[:40] or "(empty reply)"


class Meter:
    """What the key has spent so far, from the provider; None where it can't be read."""

    def __init__(self, provider: str, http: Http):
        self.provider, self.http, self.start = provider, http, None

    def read(self) -> float | None:
        try:
            if self.provider == "openrouter":
                d = self.http.call("GET", "/key", tries=2)["data"]
                return float(d.get("usage") or 0.0)
            d = self.http.call("GET", "/user/balance", tries=2)
            info = next(i for i in d["balance_infos"] if i.get("currency") == "USD")
            return -float(info["total_balance"])  # spending lowers the balance
        except Exception:
            return None

    def begin(self) -> None:
        self.start = self.read()

    def spent(self) -> float | None:
        now = self.read() if self.start is not None else None
        return None if now is None else max(0.0, now - self.start)


def openrouter_price(http: Http, model: str) -> tuple[float, float] | None:
    try:
        for m in http.call("GET", "/models", tries=2)["data"]:
            if m.get("id") == model:
                p = m["pricing"]
                return float(p["prompt"]) * 1e6, float(p["completion"]) * 1e6
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------- run
def scrub(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def load_key(env_file: Path, provider: str | None) -> tuple[str, str]:
    values = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    for name in ([provider] if provider else ["openrouter", "deepseek"]):
        k = values.get(PROVIDERS[name]["key"]) or os.environ.get(PROVIDERS[name]["key"])
        if k:
            return name, k
    want = PROVIDERS[provider]["key"] if provider else "OPENROUTER_API_KEY or DEEPSEEK_API_KEY"
    raise SystemExit(f"No key found. Put {want} in {env_file} (see .env.example).")


def summarise(step: Step, out: str) -> list[str]:
    """The lines worth keeping from a theme's own output."""
    lines = [ln.rstrip() for ln in out.splitlines() if ln.strip()]
    if step.theme == "voice":
        keep = [ln.strip() for ln in lines if ln.startswith("     ")]
    elif step.theme == "generative_ui":
        keep = [ln for ln in lines if ln.startswith("[") or "no model path" in ln
                or (not ln.startswith(" ") and re.search(r"\b\d+ of \d+\b", ln))]
    elif step.theme == "skills" and step.demo == "skill_eval":
        rows = re.findall(r"^\|\s*\w+\s*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)/(\d+)\s*\|", out, re.M)
        if rows:
            b = [sum(int(r[i]) for r in rows) for i in range(4)]
            keep = [f"{len(rows)} cases: checks passed without skills {b[0]}/{b[1]}, with skills {b[2]}/{b[3]}"]
        else:
            keep = []
    elif step.theme == "skills":
        keep = [ln for ln in lines if re.search(r"requests\. Accuracy", ln)]
    elif step.theme == "computer_use" and step.demo == "first_model_run":
        rows = re.findall(r"^\|\s*\w+\s*\|[^|]+\|\s*(yes|no|-)\s*\|\s*(yes|no)\b", out, re.M)
        keep = ([f"{len(rows)} runs: model recovered {sum(r[1] == 'yes' for r in rows)}, scripted planner "
                 f"{sum(r[0] == 'yes' for r in rows)} on the same scenarios"] if rows else [])
        keep += [ln.strip() for ln in lines if re.search(r"model calls, about", ln)]
    elif step.theme == "computer_use":
        keep = [ln.strip() for ln in lines if ln.strip().startswith("Recovered")]
    elif step.theme == "image_video":
        keep = [ln.strip() for ln in lines if re.search(r"\d+/\d+ scenarios pass", ln)]
    else:
        keep = []
    return keep[:8] or lines[-3:]


def metrics(step: Step, out: str) -> dict:
    """Numbers for the report: cases, how many were right, and (where the eval measures it) how many were wrong
    with nobody asked. Read from the theme's own output; empty if its format isn't recognised."""
    cases = right = 0
    unasked: int | None = None
    unit = "cases"
    lines = [ln for ln in out.splitlines() if ln.strip() and not ln.lstrip().startswith("|")]
    if step.theme == "generative_ui":
        for ln in lines:
            if m := re.search(r"right (\d+) of (\d+)", ln):
                right += int(m.group(1)); cases += int(m.group(2))
                if u := re.search(r"wrong and unreviewed (\d+)", ln):
                    unasked = (unasked or 0) + int(u.group(1))
            elif m := re.search(r"(\d+) of (\d+) (?:quotes fully correct|scenarios pass)", ln):
                right += int(m.group(1)); cases += int(m.group(2))
            elif m := re.search(r"^Bad drafts caught: (\d+) of (\d+)", ln):
                right += int(m.group(1)); cases += int(m.group(2))
            elif m := re.search(r"^Good drafts wrongly rejected: (\d+) of (\d+)", ln):
                right += int(m.group(2)) - int(m.group(1)); cases += int(m.group(2))
    elif step.theme == "voice":
        for ln in lines:
            if ln.startswith("     ") and (m := re.search(r"(\d+)/(\d+)[^|]*?passed", ln)):
                right += int(m.group(1)); cases += int(m.group(2))
        unit = "calls"
        if not cases and "kappa" in out:   # the QA scorer reports agreement with human reviewers instead of pass counts
            ks = [float(x) for x in re.findall(r"\s(-?\d\.\d+|1\.0)\s*$", out, re.M)]
            if ks:
                return {"note": f"agreement with human QA: mean kappa {sum(ks) / len(ks):.2f}"}
    elif step.theme == "skills" and step.demo == "skill_eval":
        rows = re.findall(r"^\|\s*\w+\s*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)/(\d+)\s*\|", out, re.M)
        right, cases, unit = sum(int(r[2]) for r in rows), sum(int(r[3]) for r in rows), "checks"
    elif step.theme == "skills":
        if m := re.search(r"(\d+) requests\. Accuracy (\d+)%", out):
            cases = int(m.group(1)); right = round(cases * int(m.group(2)) / 100); unit = "requests"
    elif step.theme == "computer_use" and step.demo == "first_model_run":
        rows = re.findall(r"^\|\s*\w+\s*\|[^|]+\|\s*(?:yes|no|-)\s*\|\s*(yes|no)\b", out, re.M)
        cases, right, unit = len(rows), sum(r == "yes" for r in rows), "runs"
    elif step.theme == "computer_use":
        for m in re.finditer(r"Recovered (\d+) of (\d+)", out):
            right += int(m.group(1)); cases += int(m.group(2))
        unit = "failures"
    elif step.theme == "image_video":
        for m in re.finditer(r"(\d+)/(\d+) scenarios pass", out):
            right += int(m.group(1)); cases += int(m.group(2))
        unit = "scenarios"
    return {"cases": cases, "right": right, "unasked": unasked, "unit": unit} if cases else {}


def missing_modules(mods: list[str]) -> list[str]:
    if not mods:
        return []
    code = "import importlib.util,sys;print(','.join(m for m in sys.argv[1:] if importlib.util.find_spec(m) is None))"
    r = subprocess.run([sys.executable, "-c", code, *mods], capture_output=True, text=True)
    return [m for m in r.stdout.strip().split(",") if m]


def estimate_table(steps: list[Step], price: tuple[float, float], price_src: str) -> tuple[str, float, float]:
    by_theme: dict[str, list[float]] = {}
    for s in steps:
        lo, hi = s.cost(price)
        t = by_theme.setdefault(s.theme, [0, 0, 0, 0])
        t[0] += s.calls[0]; t[1] += s.calls[1]; t[2] += lo; t[3] += hi
    lines = ["| Theme | Model calls | Cost (USD) |", "|---|---|---|"]
    for t, (c0, c1, lo, hi) in by_theme.items():
        lines.append(f"| {t} | {c0:,} to {c1:,} | {lo:.2f} to {hi:.2f} |")
    tl, th = sum(v[2] for v in by_theme.values()), sum(v[3] for v in by_theme.values())
    lines.append(f"| **all** | | **{tl:.2f} to {th:.2f}** |")
    lines.append(f"\nPrice: ${price[0]:.2f} per 1M input tokens, ${price[1]:.2f} per 1M output ({price_src}).")
    return "\n".join(lines), tl, th


def _load_state(resume: str) -> dict:
    runs = sorted(p.name for p in RUNS.iterdir() if (p / "state.json").exists()) if RUNS.exists() else []
    rid = (runs[-1] if runs else None) if resume == "latest" else resume
    if not rid or not (RUNS / rid / "state.json").exists():
        raise SystemExit(f"No run to resume ({resume}). Runs are in {RUNS}.")
    return json.loads((RUNS / rid / "state.json").read_text(encoding="utf-8"))


def rerender(rid: str) -> int:
    """Rewrite a finished run's report from its saved state (no calls, no key needed)."""
    state = _load_state(rid)
    steps = build_plan(state["provider"], None, state["themes"], False, None, state.get("full_cua", False))
    est = state.get("estimate_table", "")
    path = write_report(state, steps, est, RUNS / state["run"])
    print(f"Report: {path}")
    return 0


def key_problem(provider: str, key: str) -> str | None:
    """Ask the provider's free account endpoint whether it takes the key. No model call, no spend."""
    label = first_run_check.KEY_NAMES[provider][2]
    http = Http(PROVIDERS[provider]["base"], key, timeout=15)
    try:
        if provider == "openrouter":
            d = http.call("GET", "/key", tries=2).get("data") or {}
            left = d.get("limit_remaining")
            if left is not None and float(left) <= 0:
                return "it has no credit left. Add credit at https://openrouter.ai/settings/credits."
        else:
            d = http.call("GET", "/user/balance", tries=2)
            if d.get("is_available") is False:
                return "the DeepSeek account has no balance left. Top it up at https://platform.deepseek.com/top_up."
    except AuthError:
        return f"{label} refused it, so it was copied wrong or has been deleted."
    except (CallError, MalformedAnswer, Exception):
        return f"couldn't reach {label} to check it (no internet, or a firewall). The run checks again when it starts."
    return None


def first_run(args, online: bool) -> first_run_check.Report:
    with_evals = {s.theme for s in build_plan(args.provider or "openrouter", args.model, args.themes, args.all_demos, None, args.with_computer_use)
                  if s.mode != "smoke"}   # a theme with no model-mode evals needs only the smoke call
    return first_run_check.check(REPO, HERE, Path(args.env), args.themes, args.provider,
                                 packages=not args.no_preflight, package_themes=sorted(with_evals),
                                 online=key_problem if online else None)


def estimate_only(args) -> int:
    """--estimate before any key is added: the plan and the cost at the listed price. No network, no key."""
    provider = args.provider or "deepseek"
    steps = build_plan(provider, args.model, args.themes, args.all_demos, None, args.with_computer_use)
    if args.only:
        steps = [s for s in steps if s.mode == "smoke" or any(o in s.id for o in args.only)]
    table, lo, hi = estimate_table(steps, DEFAULT_PRICE, "DeepSeek's listed price for DeepSeek Flash, Dec 2026; with an "
                                                          "OpenRouter key the runner reads OpenRouter's live price instead")
    print(f"Estimate (no key yet, so no prices were looked up): {len(steps)} steps. Cap: ${args.cap:.2f}.\n")
    print(table)
    if hi > args.cap:
        print(f"\nThe high end is above the ${args.cap:.2f} cap, so the run may stop before the end; raise --cap to finish in one go.")
    for t, why in not_covered(args.themes, steps).items():
        print(f"\nNot covered: {t}. {why}")
    print("\nTo run it, add a key: python tools/live_run/live_run.py --check says how.")
    return 0


def run(args) -> int:
    if args.report_only:
        return rerender(args.report_only)
    if args.check:
        rep = first_run(args, online=True)
        print(rep.text())
        return 0 if rep.ready else 1
    rep = first_run(args, online=False)
    if args.estimate and not rep.key:
        return estimate_only(args)
    if rep.blocked:
        print(rep.text("Before the run can start"))
        return 1
    if rep.missing_themes:
        print(rep.text("Some themes can't run yet. They'll be skipped unless you install what's missing") + "\n")
    provider, key = load_key(Path(args.env), args.provider)
    cfg = PROVIDERS[provider]
    model = args.model or cfg["model"]
    base = args.base_url or cfg["base"]
    themes = args.themes
    steps = build_plan(provider, args.model, themes, args.all_demos, args.base_url, args.with_computer_use)
    if args.only:
        steps = [s for s in steps if s.mode == "smoke" or any(o in s.id for o in args.only)]
    if args.step_timeout:
        for s in steps:
            s.timeout = min(s.timeout, args.step_timeout)
    http = Http(base, key, timeout=args.call_timeout)

    price, price_src = DEFAULT_PRICE, "DeepSeek's price list, Dec 2026; the provider's real price may differ"
    if provider == "openrouter":
        live = openrouter_price(http, model)
        if live:
            price, price_src = live, "OpenRouter's live price for this model"
    table, lo, hi = estimate_table(steps, price, price_src)

    prior = _load_state(args.resume) if args.resume else None
    if prior and (prior["provider"], prior["model"]) != (provider, model):
        raise SystemExit(f"Run {prior['run']} used {prior['provider']} / {prior['model']}; resume it with the same key and model.")
    done = {k for k, v in (prior or {}).get("steps", {}).items() if v["status"] in ("done", "skipped")}
    todo = [s for s in steps if s.id not in done]
    print(f"Live run: {provider} / {model}" + (f" (resuming {prior['run']})" if prior else ""))
    print(f"Steps to run: {len(todo)} of {len(steps)}. Cap: ${args.cap:.2f}.\n")
    print(table)
    _, rem_lo, rem_hi = estimate_table(todo, price, price_src)
    if args.resume:
        print(f"\nStill to run: ${rem_lo:.2f} to ${rem_hi:.2f}.")
    if rem_hi > args.cap:
        print(f"\nThe high end is above your cap, so the run may stop before the end; raise --cap to finish in one go.")
    for t, why in not_covered(themes, steps).items():
        print(f"\nNot covered: {t}. {why}")
    if args.estimate:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("\nAdd --yes to start without asking.")
            return 1
        if input("\nStart? [y/N] ").strip().lower() not in ("y", "yes"):
            return 1

    # state: a new run, or the one being resumed (created only once the run starts)
    if prior:
        state, rid = prior, prior["run"]
    else:
        rid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")[:-3]
        state = {"run": rid, "provider": provider, "model": model, "themes": themes, "cap": args.cap, "steps": {}, "spent": 0.0,
                 "spent_source": "estimate", "standin": bool(args.base_url), "full_cua": bool(args.with_computer_use or args.all_demos),
                 "started": datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"), "estimate_table": table}
    run_dir = RUNS / rid
    (run_dir / "logs").mkdir(parents=True, exist_ok=True)
    state["cap"] = args.cap
    meter = Meter(provider, http)
    meter.begin()
    if meter.start is not None:
        state["spent_source"] = "provider"
    spent_before = float(state.get("spent", 0.0))
    est_spent = spent_before
    smoke_failed: set[str] = set()
    stopped = ""

    def save():
        (run_dir / "state.json").write_text(scrub(json.dumps(state, indent=1), key), encoding="utf-8")

    for s in todo:
        rec = state["steps"].setdefault(s.id, {})
        rec.update(theme=s.theme, demo=s.demo, check=s.check, mode=s.mode)
        _, step_hi = s.cost(price)
        measured = meter.spent()
        spent = spent_before + measured if measured is not None else est_spent
        if s.mode != "rules" and spent + step_hi > args.cap:
            stopped = f"Stopped before {s.id}: ${spent:.2f} spent, and this step could cost up to ${step_hi:.2f}, past the ${args.cap:.2f} cap."
            print("\n" + stopped)
            rec.update(status="pending", note="not run: cap")
            break
        if s.mode == "model" and s.theme in smoke_failed:
            rec.update(status="skipped", note="smoke call failed for this theme")
            print(f"\n[{s.mode}] {s.id}: skipped, the smoke call failed")
            continue
        if s.note.startswith("not run"):
            rec.update(status="skipped", note=s.note)
            print(f"\n[{s.mode}] {s.id}: skipped, {s.note}")
            continue
        miss = [] if args.no_preflight else missing_modules(s.needs)
        if miss:
            rec.update(status="skipped", note=f"needs {', '.join(miss)}: run live_run.py --check to see what to type")
            print(f"\n[{s.mode}] {s.id}: skipped, {rec['note']}")
            continue
        print(f"\n[{s.mode}] {s.id} …", flush=True)
        t0 = time.time()
        if s.mode == "smoke":
            try:
                reply = smoke(http, model, s.vision)
                rec.update(status="done", lines=[f"answered: {reply}"])
            except AuthError as e:
                rec.update(status="failed", lines=[f"the provider refused the key ({e})"])
                stopped = f"The provider refused the key ({e}). Check {cfg['key']} in {args.env}."
                print("  " + stopped)
                save()
                break
            except MalformedAnswer as e:
                rec.update(status="failed", lines=[f"malformed answer: {scrub(str(e), key)}"])
                smoke_failed.add(s.theme)
            except CallError as e:
                rec.update(status="failed", lines=[str(e)])
                smoke_failed.add(s.theme)
            print("  " + "; ".join(rec["lines"]))
        else:
            env = {k: v for k, v in os.environ.items() if k not in ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "LLM_API_KEY")}
            env.update(s.env)
            env["PYTHONUNBUFFERED"] = "1"
            if s.mode == "model":
                env[cfg["key"]] = key
                if env.get("LLM_PROVIDER") == "custom":
                    env["LLM_API_KEY"] = key
            try:
                p = subprocess.run([sys.executable, *s.argv], cwd=REPO / s.cwd, env=env, capture_output=True, text=True,
                                   timeout=s.timeout)
                out, code = p.stdout + p.stderr, p.returncode
            except subprocess.TimeoutExpired as e:
                out = ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")) + "\n(timed out)"
                code = -1
            out = scrub(out, key)
            (run_dir / "logs" / (s.id.replace("/", "__") + ".log")).write_text(out, encoding="utf-8")
            rec.update(status="done" if code == 0 else "failed", exit=code, lines=summarise(s, out), metrics=metrics(s, out))
            if code != 0 and "(timed out)" in out:
                rec["lines"] = rec["lines"][-2:] + [f"timed out after {s.timeout} s"]
            for ln in rec["lines"]:
                print("  " + ln)
        rec["seconds"] = round(time.time() - t0, 1)
        if s.mode != "rules":
            lo_s, hi_s = s.cost(price)
            est_spent += hi_s
            rec["estimate"] = [round(lo_s, 4), round(hi_s, 4)]
        measured_before = measured
        measured = meter.spent()
        if s.mode != "rules" and measured is not None and measured_before is not None:
            rec["cost"] = round(measured - measured_before, 4)
        state["spent"] = round(spent_before + measured, 4) if measured is not None else round(est_spent, 4)
        save()

    state["stopped"] = stopped
    save()
    report = write_report(state, steps, table, run_dir)
    print(f"\nReport: {report}")
    failed = [k for k, v in state["steps"].items() if v.get("status") == "failed"]
    if failed or stopped:
        print(f"To carry on: python tools/live_run/live_run.py --resume {rid} --cap <new cap>")
    return 0 if not failed and not stopped else 2


def _describe(theme: str, demo: str, check: str) -> str:
    """What a row tests, in plain words."""
    if theme == "generative_ui":
        readme = (REPO / "generative_ui_agents" / "README.md")
        if readme.exists():
            m = re.search(r"^\| \[[^\]]+\]\(\./" + re.escape(demo) + r"\) \| ([^|]+) \|", readme.read_text(encoding="utf-8"), re.M)
            if m:
                return m.group(1).strip()
        return check
    if theme == "voice":
        return {"calls": "scripted and held-out phone calls", "replays": "replayed calls", "routing": "routing callers",
                "judge vs human QA": "scoring calls like a human QA reviewer"}.get(check, check)
    if theme == "computer_use" and demo == "first_model_run":
        return ("nine step-capped runs across invoice entry, access provisioning and price monitoring: no faults, text "
                "planted in the page, a lost session around a submit, a changed page")
    if theme == "computer_use":
        return "recovering from planted failures (layout changes, expired sessions, popups, slow pages, planted instructions)"
    return check


def _name(demo: str) -> str:
    words = re.sub(r"_agent$", "", demo).split("_")
    caps = {"lpg": "LPG", "ivr": "IVR", "it": "IT", "qa": "QA", "sop": "SOP", "crm": "CRM", "pv": "PV"}
    out = " ".join(caps.get(w, w) for w in words)
    return out[0].upper() + out[1:]


def _pct(m: dict) -> str:
    if m.get("note"):
        return m["note"]
    return f"{m['right']} of {m['cases']} ({m['right'] / m['cases']:.0%})" if m else ""


THEME_TITLES = {"voice": "Voice agents", "generative_ui": "Generative UI agents", "skills": "Agent skills",
                "computer_use": "Computer use agents", "image_video": "Image and video agents"}


def write_report(state: dict, steps: list[Step], estimate: str, run_dir: Path) -> Path:
    rows = state["steps"]
    model = state["model"]
    out: list[str] = []
    if state.get("standin"):
        out += ["> **SAMPLE, NOT REAL RESULTS.** This report was made against a local stand-in model that answers \"OK\" or "
                "\"{}\" to everything, to show what the report looks like and to test the runner. The model columns "
                "mean nothing here; the rules columns are real.", ""]
    spent_src = ("read from the provider" if state.get("spent_source") == "provider"
                 else "estimated, because the provider didn't report what the key spent")
    out += [f"# Live model run: {state['provider']} / {model}", "",
            f"{state.get('started', '')}. Spent **${state.get('spent', 0):.2f}** ({spent_src}); the cap was ${state['cap']:.2f}.", "",
            "**How to read this.** Each demo has test cases with known right answers. *Rules* is the demo working without a "
            "model, the way it ships. *Model* is the same cases with the model reading the words, pictures or pages. "
            "*Wrong with nobody asked* counts answers that were wrong and went through without the demo checking with a "
            "person; it's the number to watch, and only some evals measure it. Cost and time are for the model, per case."]
    if state.get("stopped"):
        out += ["", f"**The run didn't finish.** {state['stopped']}"]

    pairs: dict[tuple, dict] = {}
    for s in steps:
        if s.mode != "smoke":
            pairs.setdefault((s.theme, s.demo, s.check), {})[s.mode] = rows.get(s.id, {})

    def outcome(r: dict | None) -> str:
        if not r:
            return "no model mode"
        st = r.get("status")
        if st in (None, "pending"):
            return "not run" + (" (cap)" if r.get("note") == "not run: cap" else "")
        if st == "skipped":
            return "skipped"
        if st == "failed":
            return "failed"
        return _pct(r.get("metrics", {})) or (r.get("lines") or ["ran"])[0].replace("|", "/")

    # at a glance
    out += ["", "## At a glance", "", "| Theme | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost |",
            "|---|---|---|---|---|"]
    for theme in dict.fromkeys(s.theme for s in steps):
        tot = {"rules": [0, 0, None], "model": [0, 0, None]}
        cost, cost_known = 0.0, True
        for (t, _, _), m in pairs.items():
            if t != theme:
                continue
            for mode in ("rules", "model"):
                r = m.get(mode) or {}
                mt = r.get("metrics") or {}
                both = all((m.get(x) or {}).get("status") == "done" and ((m.get(x) or {}).get("metrics") or {}).get("cases")
                           for x in ("rules", "model"))
                if both:
                    tot[mode][0] += mt["right"]; tot[mode][1] += mt["cases"]
                    if mt.get("unasked") is not None:
                        tot[mode][2] = (tot[mode][2] or 0) + mt["unasked"]
            r = m.get("model") or {}
            if r.get("status") in ("done", "failed"):
                if "cost" in r:
                    cost += r["cost"]
                else:
                    cost_known = False
                    cost += (r.get("estimate") or [0, 0])[1]
        if theme in not_covered(state["themes"], steps):
            out.append(f"| {THEME_TITLES[theme]} | | not covered yet (see below) | | |")
            continue
        def frac(v): return f"{v[0]} of {v[1]} ({v[0] / v[1]:.0%})" if v[1] else "–"
        un = (f"{tot['rules'][2]} → {tot['model'][2]}" if tot["rules"][2] is not None and tot["model"][2] is not None else "not measured")
        out.append(f"| {THEME_TITLES[theme]} | {frac(tot['rules'])} | {frac(tot['model'])} | {un} | "
                   f"{'$%.2f' % cost if cost_known else 'up to $%.2f (estimate)' % cost} |")
    out.append("")
    out.append("The totals count only demos where both rules and model finished, so the two columns are the same cases.")

    # per theme
    for theme in dict.fromkeys(s.theme for s in steps):
        out += ["", f"## {THEME_TITLES[theme]}", ""]
        if theme in not_covered(state["themes"], steps):
            out.append(not_covered(state["themes"], steps)[theme])
            sm = rows.get(f"{theme}/smoke", {})
            out.append(f"\nSmoke call: {sm.get('status', 'not run')}, {'; '.join(sm.get('lines', []))}")
            continue
        sm = rows.get(f"{theme}/smoke", {})
        if sm.get("status") != "done":
            out.append(f"**The first test call for this theme didn't work** ({'; '.join(sm.get('lines', [])) or 'not run'}), "
                       "so its model runs were skipped.\n")
        out += ["| Demo | What's tested | Rules: right | Model: right | Wrong with nobody asked (rules → model) | Model cost per case | Model time per case |",
                "|---|---|---|---|---|---|---|"]
        notes = []
        for (t, demo, check), m in pairs.items():
            if t != theme:
                continue
            r, mo = m.get("rules") or {}, m.get("model")
            rm, mm = r.get("metrics") or {}, (mo or {}).get("metrics") or {}
            un = (f"{rm['unasked']} → {mm['unasked']}" if rm.get("unasked") is not None and mm.get("unasked") is not None
                  else f"{rm['unasked']} → –" if rm.get("unasked") is not None else "not measured")
            per_cost = per_time = ""
            if mo and mo.get("status") == "done" and mm.get("cases"):
                n = mm["cases"]
                if "cost" in mo:
                    per_cost = f"${mo['cost'] / n:.4f}"
                elif mo.get("estimate"):
                    per_cost = f"up to ${mo['estimate'][1] / n:.4f} (estimate)"
                t_case = mo.get("seconds", 0) / n
                per_time = f"{t_case:.1f} s" if t_case >= 0.1 else "under 0.1 s"
            unit = (mm or rm).get("unit", "") if (mm or rm).get("cases") else ""
            label = f"{_name(demo)}" + (f" ({unit})" if unit and unit != "cases" else "")
            out.append(f"| {label} | {_describe(theme, demo, check)} | {outcome(r)} | {outcome(mo)} | {un} | {per_cost} | {per_time} |")
            for mode, rr in (("rules", r), ("model", mo or {})):
                if rr.get("status") == "skipped":
                    notes.append(f"{_name(demo)}, {mode}: skipped because {rr.get('note', '')}.")
                elif rr.get("status") == "failed":
                    notes.append(f"{_name(demo)}, {mode}: failed. {' '.join(rr.get('lines', [])[-2:])}")
        if theme == "skills":
            notes.append("Skills compare a scripted stand-in (rules column) with the model; the skill eval counts checks passed "
                         "with the skills available, and triggering counts requests where the right skill (or none) was chosen.")
        if notes:
            out += [""] + [f"- {n}" for n in notes]

    nc = not_covered(state["themes"], steps)
    if nc:
        out += ["", "## Not covered yet", ""] + [f"- **{THEME_TITLES[t]}:** {why}" for t, why in nc.items()]
    out += ["", "## Estimate before the run", "", estimate, "", "<details><summary>Details: each step's own summary lines</summary>", "",
            "| Step | Status | Lines |", "|---|---|---|"]
    for s in steps:
        r = rows.get(s.id, {})
        out.append(f"| {s.id} | {r.get('status', 'not run')} | {'<br>'.join(x.replace('|', '/') for x in r.get('lines', [])) or r.get('note', '')} |")
    out += ["", "</details>", "", "Full logs are in `logs/` next to this report, with the key removed. Each theme's own result "
            "files are written where that theme normally writes them."]
    path = run_dir / "report.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cap", type=float, default=9.0, help="stop before going past this many US dollars (default 9, "
                    "above the default run's high estimate; about 12 with --with-computer-use)")
    ap.add_argument("--check", action="store_true", help="first-run check: what's missing (Python, packages, key) and "
                    "what to type; installs nothing, makes no model call")
    ap.add_argument("--estimate", action="store_true", help="print the plan and the cost range, make no calls")
    ap.add_argument("--yes", action="store_true", help="start without asking")
    ap.add_argument("--resume", nargs="?", const="latest", help="carry on a run (its id, or 'latest')")
    ap.add_argument("--provider", choices=list(PROVIDERS), help="which key to use when .env has both")
    ap.add_argument("--model", help="model id for every theme (default: each theme's DeepSeek Flash default)")
    ap.add_argument("--themes", nargs="+", choices=["voice", "generative_ui", "skills", "computer_use", "image_video"],
                    help="which themes (default: all five)")
    ap.add_argument("--with-computer-use", action="store_true", help="computer use: the full featured set (31 failures, "
                    "about $1.50 to $4.40) in place of the nine-run sample")
    ap.add_argument("--all-demos", action="store_true", help="computer use: every demo, not just the three featured")
    ap.add_argument("--env", default=str(HERE / ".env"), help="file holding the key (default tools/live_run/.env)")
    ap.add_argument("--base-url", help=argparse.SUPPRESS)        # tests: point at a stand-in server
    ap.add_argument("--call-timeout", type=float, default=30, help=argparse.SUPPRESS)
    ap.add_argument("--step-timeout", type=int, help=argparse.SUPPRESS)       # tests: shorter per-step timeouts
    ap.add_argument("--no-preflight", action="store_true", help=argparse.SUPPRESS)  # tests: fake themes need nothing
    ap.add_argument("--report-only", metavar="RUN", help="rewrite a run's report from its saved results ('latest' or its id)")
    ap.add_argument("--only", nargs="+", help="only steps whose id contains one of these, e.g. voice/order_support")
    args = ap.parse_args(argv)
    if not args.themes:
        args.themes = ["voice", "generative_ui", "skills", "image_video", "computer_use"]
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
