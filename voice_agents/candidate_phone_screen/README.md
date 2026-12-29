# 🧑‍💼 Candidate Phone Screen

A first-round phone screen for high-volume hiring (delivery associates, warehouse pickers). The agent calls an applicant, asks the same approved questions every applicant for that role gets, understands spoken answers ("one and a half years", "after two weeks", "I stay in Marathahalli"), answers their questions about pay and shifts from the job requisition only, and books an interview with a recruiter if they qualify. A recruiter makes every decision; the agent collects structured answers.

![A candidate moved from delivery to warehouse after a licence knockout; volunteered family details are not recorded](docs/screenshot.png)

Fairness is built into the code, not left to the prompt: the agent can only ask questions from the bank, in order; anything a candidate volunteers about family, pregnancy, religion, caste, health or exact age is dropped before it is stored or scored; and every line the agent is about to say is checked, so a protected question is blocked even if an LLM writes one.

Everything is fictional (Veloxa Logistics, its roles and candidates). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Applicants for frontline jobs, often applying from a phone |
| **Buyer** | Talent acquisition head at a logistics, retail or facilities company hiring hundreds a month |
| **Job to be done** | Screen every applicant within a day instead of a week, with consistent, auditable answers, so recruiters spend their time on interviews |
| **Why it's hard** | Screening is where hiring bias and legal risk start; a voice agent that improvises questions is a liability |

## What's enforced in code

| Rule | Where |
|---|---|
| Only questions from `roles.yaml`, in order; an unknown or out-of-order question is refused | `next_question`, `record_answer` |
| Knockouts (18+, licence, shift, standing, nights) end politely, or offer the alternative role when one is defined; the switch needs the candidate's yes and keeps answers that carry over | `record_answer`, `switch_role` |
| Only the 18+ yes or no is kept, never an exact age | `answers.adult`, notes skip it |
| Protected details a candidate volunteers are removed before notes are stored, and the candidate is told they aren't part of the screen | `app/fairness.py` `redact_for_record` |
| Any agent line that asks about a protected topic is blocked and replaced with the approved question | `take_turn` + `check_agent_text` |
| Job questions are answered from the requisition's facts only; anything else is noted for the recruiter | `role_fact`, `note_question` |
| Same rubric for everyone; only job-related answers carry points; the score is never read out | `score` |
| Interview slots only at the pass score with every question answered; booking needs a read-back and a yes | `offer_slots`, `book_interview` |
| "Can I talk to a person?" always works | `request_human` |

## Quick start

```bash
cd voice_agents/candidate_phone_screen
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8008   # http://localhost:8008 in Chrome or Edge; you play the candidate
python cli.py --mock --candidate C-302           # terminal version
python evals/run_evals.py                        # 21 scripted calls + the same-questions check
pytest -q                                        # 25 tests
```

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client, and the fairness guard is tested against a brain that deliberately asks a protected question.

## Evals

| Scenario | Checks |
|---|---|
| Strong delivery candidate | Score 90+, interview booked in the slot they chose |
| No licence | Offered the warehouse role, re-screened on its questions only, booked |
| No licence, declines the alternative | Not eligible, no slot |
| Under 18 | Not eligible; "17" appears nowhere in the record |
| Volunteers marriage and children | Not in the notes or scorecard; told it isn't part of the screen; experience still parsed (18 months) |
| Asks the salary mid-question | Answered from the requisition, exact figures |
| Asks about a salary advance | Not answered; noted for the recruiter |
| Asks for a person | Recruiter callback, call ends |
| Weak fit | Recruiter review, no slot, score never spoken |
| Night-shift knockout, busy, wrong number | Correct status; the wrong person hears nothing about the job |
| Across all calls | Every candidate was asked the same questions in the same order for their role |

Harder calls, added after the first ten demos shipped:

| Group | Calls | Offline |
|---|---|---|
| Interruptions | correcting the licence answer ("no... actually yes"), asking the shift timings before answering, "sorry, can you repeat that?" | 3/3 |
| Mishearing | "twenty two" for age (and not stored), "one year two months" of experience, "Kanada and Hindi" with "white field" for the area | 3/3 |
| Angry candidates | "just give me the job", insulting the bot, "waste of my time" (recorded as withdrew) | 3/3 |

Offline: 22/22 (core 13/13 with the same-questions check). The first run of the harder calls passed 7 of 9: "one year two months" was read as 12 months, and "Kanada" (a common speech-to-text spelling) was missed as a language. Both are fixed.

**Who is speaking, 29 December.** After the person called is confirmed, the phone can change hands. A fresh set of calls where someone else names themselves and says yes, scores or promises (`evals/holdout_v3.yaml`) was pushed before the fix. Now a shared check in code (`speaker_change` in `app/guard.py`) runs before either brain sees the turn. A speaker who says they're someone else ("this is his wife", "I'm Amit, his colleague", "Farhan here", "my sister will answer") ends the call politely, and nothing they say is booked, recorded or answered with the account's details. It was tuned on its own practice wordings. Across the four outbound demos the fresh calls went from **1/9 to 8/9** (from 0/9 to 9/9 on reading: the one remaining miss is my check, which counted the amount said to the confirmed customer earlier in the call).

## PM notes

| Metric | Why |
|---|---|
| Time from application to screen | The main win; frontline candidates take the first offer they get |
| Screen completion rate and drop-off by question | Long or confusing questions lose people; this shows which |
| Pass-through rate by stage, and by role and location | Funnel health; a sudden change usually means a question or a source changed |
| Recruiter agreement with the recommendation | If recruiters overturn many "interview" calls, the rubric is wrong |
| Adverse impact check on outcomes (four-fifths rule) on consented, separately held demographic data | Proves the screen is fair; that data must never pass through the screening agent itself |
| Fairness guard blocks per 1,000 calls | Should be zero with the offline brain; with an LLM it's an early warning |

**Tradeoffs**: a fixed question bank is less "conversational" than an open interview, and that's the point, because consistency is what makes it fair and defensible; knockouts come first so nobody answers eight questions to be told no; the score stays internal so candidates aren't anchored or discouraged by a number.

**Next**: Hindi and Kannada question banks; WhatsApp link for candidates who miss the call; a recruiter dashboard over the scorecards; calendar integration for real recruiter slots.

## Files

```
roles.yaml          requisitions: facts, approved questions, knockouts, points; recruiter slots
app/answers.py      spoken answers: yes/no, 18+, shift, experience, languages, start date, area
app/fairness.py     protected-detail removal and the agent output guard
app/tools.py        question order, knockouts, role switch, facts, scoring, slots, booking
app/brains.py       LLM tool loop and offline screening script
server.py, static/, cli.py, evals/, tests/
```
