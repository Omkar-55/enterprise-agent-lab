#!/usr/bin/env python3
"""Run every theme's evals against a live model with one key, and write one comparison report.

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
  computer_use_agents   python -m <demo>.fault_eval [--planner <provider>]        (featured demos; --all-demos for all)
  image_video_agents    not covered: their scenario evals simulate the vision model, so there is no model mode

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
                        env=model_flags.get("computer_use", {}), calls=(n * 40, n * 120), tokens=(5000, 200),
                        note="writes docs/fault_report_model.md in the demo", **{k: v for k, v in base.items()}))
    return out


def build_plan(provider: str, model: str | None, themes: list[str], all_demos: bool, base_url: str | None) -> list[Step]:
    """Every step, in order. `model` overrides each theme's default model; `base_url` points themes that
    support it at another server (used by the tests' stand-in)."""
    flags: dict = {"voice": {}, "generative_ui": {}, "skills": {}, "computer_use": {}}
    if model:
        flags["voice"]["LLM_MODEL"] = flags["generative_ui"]["LLM_MODEL"] = model
        flags["skills_argv"] = ["--model", model]
        flags["cua_argv"] = ["--model", model]
    if base_url:
        flags["voice"].update(LLM_PROVIDER="custom", LLM_BASE_URL=base_url)
        flags["generative_ui"]["LLM_BASE_URL"] = base_url
        flags["skills"]["SKILL_EVAL_BASE_URL"] = base_url.rstrip("/") + "/chat/completions"
    steps: list[Step] = []
    for t in themes:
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
            steps += cua_steps(provider, flags, all_demos)
            if base_url:
                for s in steps:
                    if s.theme == "computer_use" and s.mode == "model":
                        s.note = "not run against a stand-in: this theme always calls the provider's own address"
    return steps


NOT_COVERED = {
    "image_video": "Its scenario evals simulate the vision model's readings from what the generator drew, so they "
                   "measure the forensics and routing, not the model; there is no model mode to compare. The smoke "
                   "call checks the vision model answers.",
}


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
    elif step.theme == "computer_use":
        keep = [ln.strip() for ln in lines if ln.strip().startswith("Recovered")]
    else:
        keep = []
    return keep[:8] or lines[-3:]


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


def run(args) -> int:
    provider, key = load_key(Path(args.env), args.provider)
    cfg = PROVIDERS[provider]
    model = args.model or cfg["model"]
    base = args.base_url or cfg["base"]
    themes = args.themes
    steps = build_plan(provider, args.model, themes, args.all_demos, args.base_url)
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
    for t in themes:
        if t in NOT_COVERED:
            print(f"\nNot covered: {t}. {NOT_COVERED[t]}")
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
                 "spent_source": "estimate"}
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
            rec.update(status="skipped", note=f"needs {', '.join(miss)}: install {s.cwd.split('/')[0]}'s requirements")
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
            rec.update(status="done" if code == 0 else "failed", exit=code, lines=summarise(s, out))
            if code != 0 and "(timed out)" in out:
                rec["lines"] = rec["lines"][-2:] + [f"timed out after {s.timeout} s"]
            for ln in rec["lines"]:
                print("  " + ln)
        rec["seconds"] = round(time.time() - t0, 1)
        if s.mode != "rules":
            lo_s, hi_s = s.cost(price)
            est_spent += hi_s
            rec["estimate"] = [round(lo_s, 4), round(hi_s, 4)]
        measured = meter.spent()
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


def write_report(state: dict, steps: list[Step], estimate: str, run_dir: Path) -> Path:
    rows = state["steps"]
    src = "read from the provider" if state.get("spent_source") == "provider" else "estimated from the steps that ran (the provider didn't report spend)"
    out = [f"# Live run {state['run']}: {state['provider']} / {state['model']}", "",
           f"Spent: **${state.get('spent', 0):.2f}** ({src}), cap ${state['cap']:.2f}."]
    if state.get("stopped"):
        out += ["", f"**{state['stopped']}**"]
    out += ["", "## Smoke calls", "", "| Theme | Result |", "|---|---|"]
    for s in steps:
        if s.mode == "smoke":
            r = rows.get(s.id, {})
            out.append(f"| {s.theme} | {r.get('status', 'not run')}: {'; '.join(r.get('lines', [])) or r.get('note', '')} |")
    out += ["", "## Rules and model, side by side", "", "| Theme | Demo | Check | Rules | Model |", "|---|---|---|---|---|"]
    pairs: dict[tuple, dict] = {}
    for s in steps:
        if s.mode != "smoke":
            pairs.setdefault((s.theme, s.demo, s.check), {})[s.mode] = rows.get(s.id, {})

    def cell(r: dict | None) -> str:
        if not r:
            return "no model mode"
        if r.get("status") in (None, "pending"):
            return "not run" + (f" ({r['note']})" if r.get("note") else "")
        if r.get("status") == "skipped":
            return f"skipped: {r.get('note', '')}"
        body = "<br>".join(x.replace("|", "/") for x in r.get("lines", []))
        return ("**failed** " if r["status"] == "failed" else "") + (body or "ran")

    for (theme, demo, check), m in pairs.items():
        out.append(f"| {theme} | {demo} | {check} | {cell(m.get('rules'))} | {cell(m.get('model'))} |")
    out += ["", "## Not covered", ""]
    for t, why in NOT_COVERED.items():
        if t in state["themes"]:
            out.append(f"- **{t}:** {why}")
    out += ["", "## Estimate before the run", "", estimate, "",
            "Logs for each step are in `logs/` next to this report (the key is removed from them). Each theme's own "
            "result files are written where that theme normally writes them."]
    path = run_dir / "report.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cap", type=float, default=3.0, help="stop before going past this many US dollars (default 3)")
    ap.add_argument("--estimate", action="store_true", help="print the plan and the cost range, make no calls")
    ap.add_argument("--yes", action="store_true", help="start without asking")
    ap.add_argument("--resume", nargs="?", const="latest", help="carry on a run (its id, or 'latest')")
    ap.add_argument("--provider", choices=list(PROVIDERS), help="which key to use when .env has both")
    ap.add_argument("--model", help="model id for every theme (default: each theme's DeepSeek Flash default)")
    ap.add_argument("--themes", nargs="+", default=["voice", "generative_ui", "skills", "computer_use", "image_video"],
                    choices=["voice", "generative_ui", "skills", "computer_use", "image_video"])
    ap.add_argument("--all-demos", action="store_true", help="computer use: every demo, not just the three featured")
    ap.add_argument("--env", default=str(HERE / ".env"), help="file holding the key (default tools/live_run/.env)")
    ap.add_argument("--base-url", help=argparse.SUPPRESS)        # tests: point at a stand-in server
    ap.add_argument("--call-timeout", type=float, default=30, help=argparse.SUPPRESS)
    ap.add_argument("--step-timeout", type=int, help=argparse.SUPPRESS)       # tests: shorter per-step timeouts
    ap.add_argument("--no-preflight", action="store_true", help=argparse.SUPPRESS)  # tests: fake themes need nothing
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
