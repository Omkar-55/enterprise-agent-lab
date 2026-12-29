# 🎬 Webinar publish check

Marketing wants last week's customer webinar on the website by Friday. The recording has the presenter clicking past an internal roadmap slide, a pricing slide marked confidential, a chat notification from a colleague popping up over the slides, and the attendee chat with everyone's names down the side. The agent finds every slide and pop-up, **cuts** what must not go out, **crops** the chat away, writes **chapters on the edited timeline**, and renders the publish-ready video.

![Slides from sample recording 1 with what was kept and cut](example_output/webinar_01_slides.png)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## Scenario eval

`python evals/run_evals.py` renders 17 recordings in two sets. The **held-out set was written and pushed together with the dev set before any tuning** and is never used to tune.

**First run, before any fixes: dev 3/9 (33%), held-out 1/8 (12%).** Full table: [`evals/results.md`](evals/results.md).
