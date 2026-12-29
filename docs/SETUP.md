# Setup

Every demo has its own quick start in its README. This page covers what they share.

## What you need

Python 3.11 or newer. Three groups need something extra: the browser demos under `computer_use_agents` need `python -m playwright install chromium`, the video demos need `ffmpeg`, and the voice pages need Chrome or Edge for the microphone.

## Install the skills

The agent skills install straight from GitHub as Claude Code plugins:

```bash
claude plugin marketplace add Omkar-55/enterprise-agent-lab
claude plugin install finance-skills@enterprise-agent-lab
```

The other bundles are `revenue-skills`, `operations-skills`, `product-ai-skills` and `compliance-skills`, or `enterprise-skills-all` for everything. [More on the skills](../agent_skills#use-the-skills-in-claude-code).

## Use a live model

Copy the demo's `.env.example` to `.env` and add **one** key:

| Key | Default model |
|---|---|
| `DEEPSEEK_API_KEY` | `deepseek-flash` |
| `OPENROUTER_API_KEY` | `deepseek/deepseek-v4.1-flash`, or any OpenRouter model that supports what the demo needs |

The `computer_use_agents` demos also need `--planner deepseek` or `--planner openrouter` on the command. The skills run inside Claude Code; a key is only needed for their with-and-without-skill comparison. Some demos accept other providers too, and their READMEs say which.

To measure many demos at once, the [live run](../tools/live_run) compares offline rules with a real model across all five themes, with a nine-run sample for computer use. It prints the cost before it starts and stops at a spending cap, $9 by default. On Dec 29 the estimate was about $4 to $8.50 at DeepSeek Flash prices, or $5 to $11.50 with the full computer use set. It hasn't been run against a real provider yet.

```bash
cp tools/live_run/.env.example tools/live_run/.env     # add one key
python tools/live_run/live_run.py --check              # says what's missing and what to type
python tools/live_run/live_run.py --estimate           # shows the plan and cost, makes no model calls
```
