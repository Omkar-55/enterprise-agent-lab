# Testing: what we learned, and what isn't proven

How the demos are tested, what the tests found, and where the evidence stops. The [front page](README.md) has the short version.

## What testing taught us

- **An agent can say it did something it never did.** Before any real model was tried, a fake one said "I've refunded you" without doing anything. Those words reached the caller in all 15 voice demos that had a model mode. Code now replaces such claims, though it can't catch every wording. [What was tested](voice_agents#model-mode-tested-with-a-model-that-misbehaves)
- **A lost session can hide a finished payment.** When the login expired just as Submit was pressed, the first invoice agent keyed the invoice again, and only the portal's duplicate check stopped a second payment. Agents now look the result up before any redo. Across 16 demos they recovered from 151 of 167 planted failures. [What broke when we broke the page](computer_use_agents/WHAT_BROKE.md)
- **Pages can hide text that only the model reads.** Six of seven hiding tricks, such as white on white or tiny type, put planted instructions in front of the computer use agents. Those six are now filtered out, and approval gates hold even if a model obeys the page. [The tricks tried](computer_use_agents/cua_kit/docs/injection_report.md)
- **Fix the cause, not the example.** Missed calls in seven voice demos came down to three causes, and one shared fix took them from 12 to 24 of 28 on calls written before the fix. [Voice lessons](voice_agents/LESSONS.md)
- **Real files are messy.** Five skills passed 4 of 15 messy files both before and after fixes that covered only the spellings already seen. Reading by meaning took the next set from 1 to 10 of 11. Then a separate AI helper that hadn't seen the code wrote 39 new cases for eight skills, and 28 passed on the first run. [What messy files taught us](agent_skills/MESSY_FILES.md)

All of this is offline testing. Nothing here has run on a live model yet; [one command](tools/live_run) is ready to do it.

## How it's tested

[GitHub Actions](https://github.com/Omkar-55/enterprise-agent-lab/actions) runs a theme's offline tests whenever that theme changes, with no keys. Voice calls are graded on what the agent did, computer use agents work through mock apps in a real browser, skills are compared with saved correct outputs, every generated screen is validated, and image demos are scored against known answers.

Many demos also run harder or unseen cases. Their READMEs give the pass rate and list the known misses.

**What "unseen" means here.** A case counts as unseen only if it was pushed to this repo before the demo's first run on it, or before the fix it tests, so anyone can check the order in the commit history. Some older sets were committed together with the change they test. Their READMEs may still give a score, but the history can't prove the order, so this page and the front page don't rely on them.

## What isn't proven yet

- **No demo has been run on a live model yet.** The model code is tested against stand-in models and mocked responses only. Offline mode uses rules, scripts or canned responses.
- **Offline scores measure the code around the model, not the model.** Quality, speed and cost with a real model are still to be measured. Cost figures in the READMEs are estimates from published prices.
- **Offline rules often miss wording they haven't seen.** On their first unseen calls, four recent voice demos did poorly: shift fill caller 3 of 8, sales call logger 3 of 6, discovery interviewer 1 of 5 and warm handover desk 1 of 6. Closing that gap is the model's job, and it still has to be measured.
- **Voice quality is untested.** The tests use text. Accents, background noise and interruptions need real calls.
- **All data is synthetic**, and the business systems are mock apps. Targets in the "PM notes" are proposals, not results.

These are demos to learn from and build on, not production systems.
