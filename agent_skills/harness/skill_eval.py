#!/usr/bin/env python3
"""Does a skill make the model better? Run each eval case twice and score both.

  baseline : the model gets the task and the input data in the prompt. No tools.
  skill    : same task and data, plus what an agent like Claude Code gives it:
             the list of installed skills (name + description), and tools to
             load a skill, read its files, write a scratch file and run the
             skill's scripts. The model decides on its own whether to use them.

Every answer is scored by deterministic graders (numbers within tolerance,
required mentions, label accuracy against a reference, PRD lint score), so the
comparison does not depend on a judge model.

Works with any OpenAI-compatible chat API that supports tool calls:
  OpenRouter (default), DeepSeek, or `--provider mock` to test the plumbing
  offline. Keys come from the environment or agent_skills/.env.

Usage (from agent_skills/):
  python3 harness/skill_eval.py                         # all cases, both modes, model from .env
  python3 harness/skill_eval.py --model anthropic/claude-sonnet-4.5 --repeats 3
  python3 harness/skill_eval.py --cases triage_queue --mode skill -v
  python3 harness/skill_eval.py --provider mock         # no key, no network
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
PROVIDERS = {
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
    "deepseek": ("https://api.deepseek.com/chat/completions", "DEEPSEEK_API_KEY"),
}
MAX_STEPS = 14
TOOL_OUTPUT_LIMIT = 12000


# --------------------------------------------------------------------------- env
def load_env(path: Path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ------------------------------------------------------------------------ skills
def read_frontmatter(skill_dir: Path):
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    meta = {}
    for line in m.group(1).splitlines():
        mm = re.match(r"^(name|description):\s*(.*)$", line)
        if mm:
            meta[mm.group(1)] = mm.group(2).strip()
    return meta, m.group(2)


def skill_catalog():
    out = []
    for d in sorted(p for p in SKILLS.iterdir() if (p / "SKILL.md").exists()):
        meta, _ = read_frontmatter(d)
        out.append((meta["name"], meta["description"]))
    return out


def _inside(base: Path, rel: str) -> Path:
    p = (base / rel).resolve()
    if p != base.resolve() and base.resolve() not in p.parents:
        raise ValueError(f"path escapes {base.name}/: {rel}")
    return p


class Sandbox:
    """Tools the model gets in skill mode. Everything is confined to the skills
    folder (read-only) and a temporary workspace (read/write)."""

    def __init__(self, workspace: Path):
        self.ws = workspace
        self.calls = []

    def load_skill(self, name):
        d = SKILLS / name
        if not (d / "SKILL.md").exists():
            return f"error: no skill named {name!r}"
        _, body = read_frontmatter(d)
        return f"Skill '{name}' loaded. Its files are under skills/{name}/.\n\n{body}"

    def read_skill_file(self, skill, path):
        p = _inside(SKILLS / skill, path)
        return p.read_text(encoding="utf-8") if p.is_file() else f"error: {path} not found in {skill}"

    def write_file(self, path, content):
        p = _inside(self.ws, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"wrote {path} ({len(content)} chars)"

    def run_skill_script(self, skill, script, args=None):
        sp = _inside(SKILLS / skill / "scripts", Path(script).name)
        if not sp.is_file() or sp.suffix != ".py":
            return f"error: {script} is not a script of {skill}"
        argv = [str(a) for a in (args or [])]
        # Let the model refer to skill files as skills/<skill>/... or by the skill-relative path.
        fixed = []
        for a in argv:
            cand = SKILLS / skill / a
            if not (self.ws / a).exists() and cand.exists():
                a = str(cand)
            elif a.startswith("skills/"):
                a = str(_inside(SKILLS.parent, a))
            fixed.append(a)
        r = subprocess.run([sys.executable, str(sp), *fixed], cwd=self.ws, capture_output=True, text=True, timeout=60)
        out = r.stdout + (f"\n[stderr]\n{r.stderr}" if r.stderr else "") + f"\n[exit code {r.returncode}]"
        return out

    def dispatch(self, name, args):
        self.calls.append(name)
        try:
            fn = getattr(self, name)
            if name not in TOOL_NAMES:
                raise AttributeError
            out = fn(**args)
        except (TypeError, AttributeError):
            out = f"error: bad tool call {name}({args})"
        except Exception as e:  # tool errors go back to the model, as in a real agent
            out = f"error: {e}"
        return out[:TOOL_OUTPUT_LIMIT]


def _tool(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}}


TOOLS = [
    _tool("load_skill", "Load a skill's full instructions (SKILL.md). Do this before using a skill.",
          {"name": {"type": "string"}}, ["name"]),
    _tool("read_skill_file", "Read a file inside a skill folder, e.g. references/taxonomy.md.",
          {"skill": {"type": "string"}, "path": {"type": "string"}}, ["skill", "path"]),
    _tool("write_file", "Write a file in your working folder (for example a labelled CSV).",
          {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _tool("run_skill_script", "Run a Python script from a skill's scripts/ folder. Paths in args are relative to your working folder; skill files like assets/x.json resolve inside the skill.",
          {"skill": {"type": "string"}, "script": {"type": "string"},
           "args": {"type": "array", "items": {"type": "string"}}}, ["skill", "script"]),
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


# ------------------------------------------------------------------------ client
class ChatClient:
    def __init__(self, provider, model):
        self.provider, self.model = provider, model
        if provider == "mock":
            return
        url, key_env = PROVIDERS[provider]
        self.url = os.environ.get("SKILL_EVAL_BASE_URL", url)
        self.key = os.environ.get(key_env)
        if not self.key:
            sys.exit(f"Set {key_env} in the environment or agent_skills/.env (see .env.example).")

    def chat(self, messages, tools=None):
        body = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            body["tools"] = tools
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
            "X-Title": "enterprise-agent-lab skill eval"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:300]
                if e.code in (429, 500, 502, 503) and attempt < 3:
                    time.sleep(2 ** attempt * 3)
                    continue
                raise RuntimeError(f"{self.provider} HTTP {e.code}: {detail}") from None
        if "choices" not in data:
            raise RuntimeError(f"unexpected response: {str(data)[:300]}")
        return data["choices"][0]["message"], data.get("usage", {})


class MockClient:
    """Offline stand-in that behaves like an agent that follows the skill.
    It only exists to test the harness end to end without a key."""

    def __init__(self, case):
        self.case, self.step = case, 0
        self.provider, self.model = "mock", "mock"

    def chat(self, messages, tools=None):
        self.step += 1
        c = self.case
        if not tools:
            return {"role": "assistant", "content": "I would need to compute this carefully; roughly, things look fine."}, {}
        last = messages[-1]
        if self.step == 1:
            return self._call("load_skill", {"name": c["skill"]}), {}
        if c["skill"] == "llm-cost-latency" and self.step == 3:
            return self._call("run_skill_script", {"skill": c["skill"], "script": "llm_costs.py", "args": [
                "input/llm_requests.csv", "--prices", "prices.json", "--scenarios", "input/scenarios.json",
                "--monthly-scale", "100", "--format", "md"]}), {}
        if c["skill"] == "contract-obligations" and self.step == 3:
            return self._call("run_skill_script", {"skill": c["skill"], "script": "obligations.py", "args": [
                "extractions.json", "--as-of", "2026-12-29", "--contracts-dir", "input", "--format", "md"]}), {}
        if c["skill"] == "support-ticket-triage" and self.step == 2:
            ref = (SKILLS / c["skill"] / "examples/tickets_labelled.csv").read_text()
            return self._call("write_file", {"path": "labelled.csv", "content": ref}), {}
        if (c["skill"] != "support-ticket-triage" and self.step == 2) or (c["skill"] == "support-ticket-triage" and self.step == 3):
            if c["skill"] == "bank-statement-underwriting":
                emi = "25000" if "salaried" in c["id"] else "15000"
                args = [f"input/{Path(c['input_file']).name}", "--proposed-emi", emi, "--format", "md"]
                return self._call("run_skill_script", {"skill": c["skill"], "script": "analyze_statement.py", "args": args}), {}
            if c["skill"] == "support-ticket-triage":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "sla_queue.py",
                                  "args": ["labelled.csv", "--now", c["now"], "--format", "md"]}), {}
            if c["skill"] == "supply-chain-exceptions":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "exceptions.py", "args": [
                    "--pos", "input/purchase_orders.csv", "--inventory", "input/inventory.csv",
                    "--shipments", "input/shipments.csv", "--as-of", "2026-12-28", "--format", "md"]}), {}
            if c["skill"] == "contract-obligations" and self.step == 2:
                ex = json.loads((SKILLS / c["skill"] / "examples/extractions.json").read_text())
                for e in ex:
                    e["file"] = Path(e["file"]).name
                return self._call("write_file", {"path": "extractions.json", "content": json.dumps(ex)}), {}
            if c["skill"] == "feedback-theme-coding":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "themes.py", "args": [
                    "input/responses.csv", "--codebook", "input/codebook.json", "--coding", "input/coding_model.csv",
                    "--compare", "input/coding_human_sample.csv", "--segment-col", "segment", "--format", "md"]}), {}
            if c["skill"] == "access-review":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "access_review.py", "args": [
                    "input/entitlements.csv", "--hr", "input/hr.csv", "--as-of", "2026-12-29", "--format", "md"]}), {}
            if c["skill"] == "sales-commission-calc":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "commissions.py", "args": [
                    "input/deals.csv", "--reps", "input/reps.csv", "--format", "md"]}), {}
            if c["skill"] == "rag-retrieval-eval":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "retrieval_eval.py", "args": [
                    "input/qrels.csv", "input/run_bm25.csv", "--compare", "input/run_hybrid_rerank.csv",
                    "--queries", "input/queries.csv", "--k", "5", "--format", "md"]}), {}
            if c["skill"] == "demand-forecast-backtest":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "backtest.py", "args": [
                    "input/actuals.csv", "input/forecasts.csv", "--items", "input/skus.csv", "--format", "md"]}), {}
            if c["skill"] == "soc2-evidence-check":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "evidence_check.py", "args": [
                    "input/evidence.csv", "--start", "2026-07-01", "--end", "2026-12-31", "--as-of", "2027-01-15",
                    "--terminations", "input/terminations.csv", "--removals", "input/removals.csv", "--format", "md"]}), {}
            if c["skill"] == "collections-prioritiser":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "ar_worklist.py", "args": [
                    "input/invoices.csv", "--customers", "input/customers.csv", "--as-of", "2026-12-29", "--format", "md"]}), {}
            if c["skill"] == "expense-claim-audit":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "audit.py", "args": ["input/claims.csv", "--format", "md"]}), {}
            if c["skill"] == "kyc-file-review":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "kyc_review.py", "args": [
                    "input/customer_files.json", "--as-of", "2026-12-29", "--format", "md"]}), {}
            if c["skill"] == "workforce-roster-check":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "roster.py", "args": [
                    "input/roster.csv", "--staff", "input/staff.csv", "--format", "md"]}), {}
            if c["skill"] == "release-notes-writer":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "release_notes.py", "args": [
                    "prepare", "input/merged_prs.json", "--version", "2.14.0", "--date", "2026-12-23", "--format", "md"]}), {}
            if c["skill"] == "llm-cost-latency" and self.step == 2:
                prices = {"currency": "USD", "per_million_tokens": {
                    "model-large": {"input": 3.0, "cached_input": 0.3, "output": 15.0},
                    "model-medium": {"input": 0.8, "cached_input": 0.08, "output": 4.0},
                    "model-small": {"input": 0.15, "cached_input": 0.015, "output": 0.6}}}
                return self._call("write_file", {"path": "prices.json", "content": json.dumps(prices)}), {}
            if c["skill"] == "customer-health-score":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "health.py", "args": [
                    "input/accounts.csv", "--as-of", "2026-12-29", "--format", "md"]}), {}
            if c["skill"] == "data-quality-contract":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "dq.py", "args": [
                    "check", "input/loan_disbursals.csv", "--contract", "input/loan_disbursals.contract.json",
                    "--previous", "input/previous_run.json", "--as-of", "2026-12-29T09:00:00+05:30", "--format", "json"]}), {}
            if c["skill"] == "incident-postmortem":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "timeline.py", "args": [
                    "timeline", "input/events.csv", "--metric", "input/error_rate.csv", "--format", "md"]}), {}
            if c["skill"] == "cloud-cost-review":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "cost_review.py", "args": [
                    "input/daily_costs.csv", "--as-of", "2026-12-28", "--resources", "input/resources.csv",
                    "--budgets", "input/budgets.csv", "--format", "md"]}), {}
            if c["skill"] == "pipeline-review":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "pipeline.py", "args": [
                    "input/deals.csv", "--quotas", "input/quotas.csv", "--as-of", "2026-12-29",
                    "--quarter-start", "2026-10-01", "--quarter-end", "2026-12-31", "--format", "md"]}), {}
            if c["skill"] == "vendor-onboarding-checks":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "check_vendors.py", "args": [
                    "input/vendor_requests.csv", "--master", "input/vendor_master.csv", "--watchlist", "input/watchlist.csv", "--format", "md"]}), {}
            if c["skill"] == "ab-test-readout":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "readout.py", "args": [
                    "readout", f"input/{Path(c['input_file']).name}", "--format", "md"]}), {}
            if c["skill"] == "metric-definition-check":
                fixed = ("SELECT COUNT(DISTINCT o.user_id) FROM orders o JOIN users u ON u.user_id = o.user_id "
                         "WHERE u.is_test = 0 AND o.status = 'completed' AND datetime(o.created_at, '+330 minutes') >= :start "
                         "AND datetime(o.created_at, '+330 minutes') < :end")
                return {"role": "assistant", "content": f"The query counts orders, not distinct users.\n```sql\n{fixed}\n```"}, {}
            if c["skill"] == "invoice-three-way-match":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "match.py", "args": [
                    "--pos", "input/pos.csv", "--grns", "input/grns.csv", "--invoices", "input/invoices.csv", "--format", "md"]}), {}
            if c["skill"] == "financial-ratio-review":
                return self._call("run_skill_script", {"skill": c["skill"], "script": "ratios.py", "args": [
                    f"input/{Path(c['input_file']).name}", "--sector", "manufacturing", "--format", "md"]}), {}
            if c["skill"] == "eval-case-writer":
                cases = (SKILLS / c["skill"] / "examples/refund_cases.jsonl").read_text()
                return {"role": "assistant", "content": f"```jsonl\n{cases}```"}, {}
            if c["skill"] == "prd-launch-brief":
                return {"role": "assistant", "content": (SKILLS / c["skill"] / "examples/good_prd.md").read_text()}, {}
        # Final answer: echo the last tool output, plus labels for triage.
        text = last.get("content", "")
        if c["skill"] == "support-ticket-triage":
            ref = list(csv.DictReader(open(SKILLS / c["skill"] / "examples/tickets_labelled.csv")))
            text += "\n```csv\nticket_id,category,priority\n" + "\n".join(f"{r['ticket_id']},{r['category']},{r['priority']}" for r in ref) + "\n```\nT-1007 is at risk."
        if c["id"] == "release_notes_from_prs":
            text = re.sub(r"<!--.*?-->", "", text).replace("TODO: migration step and deadline", "read `amount_minor`") 
            text += "\nBefore publishing I need: the TLS 1.1 cut-off date to confirm, and a release note for the disputes export."
        if c["id"] == "dq_should_we_load":
            text += "\nBlock the load: duplicate loan id L50009, a 240% rate, a trailing space in 'DISBURSED ', and customer C9999 missing."
        if c["id"] == "ap_match_batch":
            text += "\nAIS-2026-1187 is a duplicate of AIS/2026/1187. NIT-0093 needs a second approver above the limit."
        if c["id"] == "bank_stressed_memo":
            text += "\nRecommendation: refer to credit officer; 2 NACH returns; RTGS credit of INR 450,000."
        return {"role": "assistant", "content": text}, {}

    def _call(self, name, args):
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{self.step}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


# ---------------------------------------------------------------------- run case
def build_messages(case, mode, workspace):
    data = ""
    if case.get("input_file"):
        src = SKILLS / case["skill"] / case["input_file"]
        dst = workspace / "input" / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dst)
        data = f"\n\nInput file `input/{src.name}`:\n```\n{src.read_text()}\n```"
        for extra in case.get("extra_files", []):
            e = SKILLS / case["skill"] / extra
            shutil.copy(e, workspace / "input" / e.name)
            data += f"\n\nInput file `input/{e.name}`:\n```\n{e.read_text()}\n```"
    if mode == "baseline":
        system = "You are a careful analyst at a company. Answer the user's request."
    else:
        cat = "\n".join(f"- {n}: {d}" for n, d in skill_catalog())
        system = ("You are a careful analyst at a company, working as an agent with tools. "
                  "These skills are installed. If one fits the request, load it with load_skill and follow it; "
                  "you can run its scripts with run_skill_script.\n\nInstalled skills:\n" + cat)
    return [{"role": "system", "content": system}, {"role": "user", "content": case["task"] + data}]


def run_case(case, mode, client_factory, verbose=False):
    ws = Path(tempfile.mkdtemp(prefix="skill-eval-"))
    try:
        client = client_factory(case)
        sb = Sandbox(ws)
        messages = build_messages(case, mode, ws)
        tools = TOOLS if mode == "skill" else None
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        t0 = time.time()
        final = ""
        for _ in range(MAX_STEPS):
            msg, u = client.chat(messages, tools)
            for k in usage:
                usage[k] += int(u.get(k) or 0)
            calls = msg.get("tool_calls") or []
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            if not calls:
                final = msg.get("content") or ""
                break
            for call in calls:
                fn = call["function"]
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                out = sb.dispatch(fn["name"], args)
                if verbose:
                    print(f"    -> {fn['name']}({json.dumps(args)[:120]})")
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": out})
        else:
            final = "[stopped: too many steps]"
        return {"answer": final, "tool_calls": sb.calls, "usage": usage, "seconds": round(time.time() - t0, 1)}
    finally:
        shutil.rmtree(ws, ignore_errors=True)


# ----------------------------------------------------------------------- graders
def _numbers(text, percent=False):
    t = text.replace("\u20b9", " ")
    if percent:
        return [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", t)]
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", t)]


def _labels_from_answer(text):
    rows = {}
    for block in re.findall(r"```(?:csv)?\n(.*?)```", text, re.S) or [text]:
        lines = [l for l in block.strip().splitlines() if l.strip()]
        hdr_idx = next((i for i, l in enumerate(lines) if "ticket_id" in l.lower()), None)
        if hdr_idx is None:
            continue
        reader = csv.DictReader(io.StringIO("\n".join(lines[hdr_idx:])))
        for r in reader:
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
            if r.get("ticket_id"):
                rows[r["ticket_id"]] = r
    return rows


def _load_script(skill, script):
    path = SKILLS / skill / "scripts" / script
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(path.parent))
    return mod


def _load_prd_lint():
    return _load_script("prd-launch-brief", "prd_lint.py").lint


def grade(case, answer):
    results = []
    for g in case["graders"]:
        t = g["type"]
        ok, detail = False, ""
        if t == "number_near":
            nums = _numbers(answer, g.get("percent", False))
            hits = [n for n in nums if abs(n - g["target"]) <= g["tol"] * g["target"]]
            ok, detail = bool(hits), f"found {hits[:3]}" if hits else "no matching number"
        elif t == "contains_all":
            missing = [p for p in g["patterns"] if not re.search(p, answer, re.I)]
            ok, detail = not missing, f"missing {missing}" if missing else ""
        elif t == "contains_any":
            ok = any(re.search(p, answer, re.I) for p in g["patterns"])
        elif t == "contains_none":
            bad = [p for p in g["patterns"] if re.search(p, answer, re.I)]
            ok, detail = not bad, f"matched {bad}" if bad else ""
        elif t == "near":
            for m in re.finditer(g["a"] if g.get("regex_a") else re.escape(g["a"]), answer):
                window = answer[max(0, m.start() - g["window"]): m.end() + g["window"]]
                if re.search(g["b"], window, re.I):
                    ok = True
                    break
        elif t == "labels":
            ref = {r["ticket_id"]: r for r in csv.DictReader(open(SKILLS / case["skill"] / g["expected_file"]))}
            got = _labels_from_answer(answer)
            match = sum(1 for k, r in ref.items() if got.get(k, {}).get(g["field"], "").lower() == r[g["field"]].lower())
            acc = match / len(ref)
            ok, detail = acc >= g["min"], f"{match}/{len(ref)}"
        elif t == "evalset_check":
            mod = _load_script("eval-case-writer", "check_eval_set.py")
            blocks = re.findall(r"```(?:jsonl|json)?\n(.*?)```", answer, re.S) or [answer]
            cases = []
            for line in "\n".join(blocks).splitlines():
                line = line.strip()
                if line.startswith("{"):
                    try:
                        cases.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
            reqs = mod.read_requirements(SKILLS / case["skill"] / g["spec"])
            res = mod.check(cases, reqs) if cases else {"valid": False, "errors": ["no cases"], "warnings": []}
            ok = res["valid"] and len(res["warnings"]) <= g.get("max_warnings", 3)
            detail = f"{len(cases)} cases, {len(res['errors'])} errors, {len(res['warnings'])} warnings"
        elif t == "metric_check":
            mod = _load_script("metric-definition-check", "check_metric.py")
            blocks = re.findall(r"```sql\n(.*?)```", answer, re.S | re.I)
            if not blocks:
                ok, detail = False, "no ```sql block"
            else:
                metrics = json.loads((SKILLS / "metric-definition-check/assets/metrics.json").read_text())
                con = mod.load_fixture(SKILLS / "metric-definition-check/examples/fixture")
                res = mod.check(g["metric"], blocks[-1], metrics, con)
                ok, detail = res["verdict"] == "pass", f"verdict {res['verdict']} {res['likely_bug']}"
        elif t == "prd_lint":
            md = re.sub(r"^```(?:markdown|md)?\n|```\s*$", "", answer.strip())
            score = _load_prd_lint()(md)["score"]
            ok, detail = score >= g["min"], f"score {score}"
        else:
            detail = f"unknown grader {t}"
        results.append({"label": g["label"], "pass": ok, "detail": detail})
    return results


# -------------------------------------------------------------------------- main
def main(argv=None):
    load_env(ROOT / ".env")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--provider", default=os.environ.get("SKILL_EVAL_PROVIDER", "openrouter"), choices=[*PROVIDERS, "mock"])
    p.add_argument("--model", default=os.environ.get("SKILL_EVAL_MODEL", "deepseek/deepseek-v4.1-flash"))
    p.add_argument("--cases", nargs="*", help="case ids (default: all)")
    p.add_argument("--mode", choices=["both", "baseline", "skill"], default="both")
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--out", type=Path, default=ROOT / "eval_results")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)

    cases = json.loads((ROOT / "harness/eval_cases.json").read_text())
    if a.cases:
        cases = [c for c in cases if c["id"] in a.cases]
    modes = ["baseline", "skill"] if a.mode == "both" else [a.mode]
    if a.provider == "mock":
        factory = MockClient
        model = "mock"
    else:
        shared = ChatClient(a.provider, a.model)
        factory = lambda case: shared  # noqa: E731
        model = a.model

    runs = []
    for c in cases:
        for mode in modes:
            for i in range(a.repeats):
                print(f"{c['id']:<20} {mode:<8} run {i + 1}/{a.repeats} ...", flush=True)
                try:
                    r = run_case(c, mode, factory, a.verbose)
                    r["grades"] = grade(c, r["answer"])
                except RuntimeError as e:
                    r = {"answer": "", "tool_calls": [], "usage": {}, "seconds": 0, "error": str(e),
                         "grades": [{"label": g["label"], "pass": False, "detail": "run failed"} for g in c["graders"]]}
                    print(f"    error: {e}")
                r.update(case=c["id"], mode=mode, run=i + 1)
                passed = sum(g["pass"] for g in r["grades"])
                print(f"    {passed}/{len(r['grades'])} checks passed, tools: {r['tool_calls'] or 'none'}")
                if a.verbose:
                    for g in r["grades"]:
                        print(f"      [{'x' if g['pass'] else ' '}] {g['label']} {g['detail']}")
                runs.append(r)

    # summary
    lines = [f"# Skill eval: {model} ({a.provider}), {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", "",
             "| Case | Baseline checks passed | With skill checks passed | Skill loaded |", "|---|---|---|---|"]
    for c in cases:
        cells = []
        for mode in ["baseline", "skill"]:
            rs = [r for r in runs if r["case"] == c["id"] and r["mode"] == mode]
            if not rs:
                cells.append("-")
                continue
            got = sum(sum(g["pass"] for g in r["grades"]) for r in rs)
            tot = sum(len(r["grades"]) for r in rs)
            cells.append(f"{got}/{tot}")
        sk = [r for r in runs if r["case"] == c["id"] and r["mode"] == "skill"]
        loaded = f"{sum('load_skill' in r['tool_calls'] for r in sk)}/{len(sk)}" if sk else "-"
        lines.append(f"| {c['id']} | {cells[0]} | {cells[1]} | {loaded} |")
    summary = "\n".join(lines) + "\n"
    print("\n" + summary)
    a.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
    (a.out / f"{stamp}_{slug}.json").write_text(json.dumps({"provider": a.provider, "model": model, "runs": runs}, indent=2))
    (a.out / f"{stamp}_{slug}.md").write_text(summary)
    print(f"saved to {a.out}/{stamp}_{slug}.json and .md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
