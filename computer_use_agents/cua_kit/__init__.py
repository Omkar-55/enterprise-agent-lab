"""cua_kit: the small shared harness behind the computer use agent demos.

- driver.PlaywrightBrowser   Playwright driver for Claude's browser use toolset
- approval.ApprovalGate      human approval before consequential clicks
- policies.make_url_policy   allow-list for navigation
- audit.AuditLog             JSONL trail of every action and approval
- scripted.ScriptedPlanner   offline planner (no API key) that drives the same toolset
- claude_agent.run_agent     Claude + SDK tool runner
"""


def load_env(*paths: str) -> None:
    """Read KEY=VALUE lines from the first .env found, without overriding variables already set."""
    import os
    from pathlib import Path

    for path in paths:
        f = Path(path)
        if f.is_file():
            for line in f.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    value = value.split(" #", 1)[0].strip().strip('"').strip("'")
                    if value:
                        os.environ.setdefault(key.strip(), value)
            return
