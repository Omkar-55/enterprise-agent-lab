# Enterprise Agent Lab

Working AI agents for everyday enterprise jobs: planning a roadmap, entering invoices, triaging claims, answering calls.

It's for product managers, engineers and business teams deciding where agents are worth using. Each demo starts from a business problem, keeps a person in charge of what matters, and says what it still gets wrong. All of them run on your laptop **without an API key**.

**[Start here](#start-here)** · **[New this week](#new-this-week)** · **[Pick your path](#pick-your-path)** · **[Run one](#quick-start)** · **[All 114 demos and skills](CATALOG.md)**

## Start here

Five demos, one per theme. If you only open one, open the first.

| See it work | What it does, and how well |
|---|---|
| <a href="generative_ui_agents/roadmap_planner_agent"><img src="generative_ui_agents/roadmap_planner_agent/docs/demo.gif" width="420" alt="Pinning a feature on a quarterly roadmap and seeing what gets bumped"></a> | **[Roadmap planner](generative_ui_agents/roadmap_planner_agent)**<br>🧩 Generative UI<br><br>Saying yes to one feature quietly bumps another. This fits customer requests to what each team can build. Pin a feature or lose an engineer, and it shows what moves and why.<br><br>**Result:** on requests it had never seen, it read 6 of 8 correctly, asked about the other 2 and made no wrong change. Both gaps are now fixed. |
| <a href="computer_use_agents/invoice_entry_agent"><img src="computer_use_agents/invoice_entry_agent/docs/run.gif" width="420" alt="The agent typing vendor invoices into an old finance portal"></a> | **[Invoice entry agent](computer_use_agents/invoice_entry_agent)**<br>🖥️ Computer use<br><br>Vendor invoices arrive as PDFs, and the finance portal has no API. The agent checks each invoice and types it in. A person approves every submit.<br><br>**Result:** recovered from 10 of 11 planted failures, such as an expired login or a popup. It stops when fields are renamed. |
| <a href="agent_skills/workflows/ai-launch-readiness"><img src="docs/assets/ai_launch_readiness.svg" width="420" alt="The verdict on a sample help desk assistant: no go, blocked by answer quality and search"></a> | **[AI launch readiness](agent_skills/workflows/ai-launch-readiness)**<br>🧰 Agent skills<br><br>Four teams each check a different part of an AI feature before launch. This puts their answers on one page, with a go or no-go and the fix for each blocker.<br><br>**Result:** stops the sample assistant, because its search finds none of the sources for questions about amounts. |
| <a href="voice_agents/lpg_refill_hinglish_line"><img src="voice_agents/lpg_refill_hinglish_line/docs/screenshot.png" width="420" alt="A caller booking a gas refill in mixed Hindi and English, with the agent's actions alongside"></a> | **[Gas refill line](voice_agents/lpg_refill_hinglish_line)**<br>🎙️ Voice<br><br>Indian callers mix Hindi and English in one sentence. The agent follows both, books the refill and puts gas leaks first.<br><br>**Result:** after a fix, 4 of 4 on calls written before that fix, up from 3. A small set, tested as text. |
| <a href="image_video_agents/claim_photo_triage"><img src="image_video_agents/claim_photo_triage/example_output/contact_sheet.png" width="420" alt="Six motor claims, each routed to fast-track, adjuster review or investigation"></a> | **[Claim photo triage](image_video_agents/claim_photo_triage)**<br>🖼️ Image and video<br><br>Small honest motor claims wait behind suspicious ones. This fast-tracks clean claims and sends reused or edited photos to an investigator, with the reason.<br><br>**Result:** passed 30 of 32 harder test cases, and fast-tracked no risky claim. |

*Results are from offline runs on made-up data, using rules in place of a model. [What isn't proven yet](#what-isnt-proven-yet) says what that leaves open.*

<!-- Live site: after GitHub Pages is on and "Publish recorded demos" has run, replace the line below with:
**No install:** [click through recorded runs in your browser](https://omkar-55.github.io/enterprise-agent-lab/) of five generative UI demos. -->
**Recorded runs:** [replay five generative UI demos](generative_ui_agents/static_demos) step by step, with nothing but Python installed.

## New this week

- **[Agent rollout review](agent_skills/workflows/agent-rollout-review):** should a pilot agent go to every customer? Checks what it may do alone, what went wrong and whether to build or buy.
- **[Policy answer desk](generative_ui_agents/policy_answer_agent):** quotes company policy word for word, and says so when no policy covers the question.
- **[Sales call logger](voice_agents/sales_call_logger):** turns a rep's spoken debrief into CRM changes, each tied to the rep's own words.
- **[Utility bill agent](computer_use_agents/utility_bill_agent):** downloads every store's monthly bills, flags spikes and late fees, and never pays.
- **[Bad-model check](voice_agents/tools/bad_model_check):** point it at your own agent to see what a lying, looping model would get past it. A typical tutorial agent scores 0 of 7.

## Pick your path

| You are | Look at |
|---|---|
| **Hiring manager**, with ten minutes | [Roadmap planner](generative_ui_agents/roadmap_planner_agent) for product thinking, [AI launch readiness](agent_skills/workflows/ai-launch-readiness) for judgment about AI quality, and [what testing taught us](TESTING.md) for how the work is checked |
| **Product manager** | [PRD and launch brief](agent_skills/skills/prd-launch-brief), [how much an agent may do alone](agent_skills/skills/agent-autonomy-policy), [AI incident review](agent_skills/skills/ai-incident-review) and [build, buy or wait](agent_skills/skills/ai-build-buy-wait) |
| **Engineer** | [What broke when we broke the page](computer_use_agents/WHAT_BROKE.md), the [bad-model check](voice_agents/tools/bad_model_check), and [workspace composer](generative_ui_agents/workspace_composer_agent), where a model writes the screen and code checks it |
| **Operations or finance lead** | [Invoice entry](computer_use_agents/invoice_entry_agent), [bank reconciliation](generative_ui_agents/bank_reconciliation_agent) and [warm handover desk](voice_agents/warm_handover_desk) |

Or browse a theme: [voice](voice_agents) · [computer use](computer_use_agents) · [agent skills](agent_skills) · [generative UI](generative_ui_agents) · [image and video](image_video_agents).

<a name="gallery"></a>

**Everything:** the [catalogue](CATALOG.md) lists all 114 demos and skills, with the business problem each one solves.

## What the demos have in common

- **The model does the messy part, code does the exact part.** Models read, listen, plan and draft. Totals, policy limits, matching and routing are plain, tested code.
- **People approve what matters.** Payments, refunds, customer replies and bug reports wait for a person, who sees the evidence next to the button.
- **Rules can't be talked around.** Identity checks, calling hours, refund caps and allowed actions are enforced outside the prompt.
- **Evals come with the product.** Demos ship with scenarios, golden outputs or ground truth, so you can compare models instead of guessing.

## What testing taught us

- **An agent can say it did something it never did.** Before any real model was tried, a fake one said "I've refunded you" without doing anything. Those words reached the caller in all 15 voice demos that had a model mode. Code now replaces such claims, though it can't catch every wording. [What was tested](voice_agents#model-mode-tested-with-a-model-that-misbehaves)
- **A lost session can hide a finished payment.** When the login expired just as Submit was pressed, the first invoice agent keyed the invoice again, and only the portal's duplicate check stopped a second payment. Agents now look the result up before any redo. Across 15 demos they recovered from 143 of 158 planted failures. [What broke when we broke the page](computer_use_agents/WHAT_BROKE.md)

[More lessons, and how the demos are tested](TESTING.md)

## What isn't proven yet

- **No demo has run on a live model yet.** Offline mode uses rules or canned responses, so the scores measure the code around the model. [One command](tools/live_run) is ready to test the real thing.
- **Offline rules often miss new wording.** The warm handover desk got 1 of 6 on its first unseen calls.
- **Voice is tested as text, and all data is synthetic.** Real calls and real systems will be harder.

These are demos to learn from and build on, not production systems. [The full list of gaps](TESTING.md#what-isnt-proven-yet)

## Quick start

You need Python 3.11 or newer. This runs the roadmap planner in your browser, with no key:

```bash
git clone https://github.com/Omkar-55/enterprise-agent-lab.git
cd enterprise-agent-lab/generative_ui_agents/roadmap_planner_agent
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --port 8123                          # open http://localhost:8123
```

<a name="install-the-skills"></a><a name="use-a-live-model"></a>

Every demo has its own quick start in its README. [Setup](docs/SETUP.md) covers installing the skills in Claude Code and adding a DeepSeek or OpenRouter key.

## Tests

[![Voice tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-voice.yml) [![Computer use tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-computer-use.yml) [![Agent skills tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-agent-skills.yml) [![Generative UI tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-generative-ui.yml) [![Image and video tests](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml/badge.svg)](https://github.com/Omkar-55/enterprise-agent-lab/actions/workflows/test-image-video.yml)

## License

[MIT](LICENSE)
