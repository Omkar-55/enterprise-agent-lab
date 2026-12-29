# 🗒️ Whiteboard to action items

At the end of a retro, workshop or planning session someone photographs the board. The agent reads **every** sticky note, turns the Actions column into tickets, resolves each owner against the **team list** and each date against the **calendar** (weekends and holidays included), merges duplicates, and lists what still needs an answer while everyone is still in the room. A pixel check counts the notes on the board, so a note the model skipped is marked on the photo.

![The sample retro board after the agent ran](example_output/board_annotated.jpg)

> **Status:** runs end to end in mock mode and in the offline tests. It has **not yet been run against a live model**; that needs a `DEEPSEEK_API_KEY` (see Run it).

## The problem

Meetings produce actions on sticky notes, and most of them quietly die there. The photo sits in a chat; nobody types the notes up; "RK" could be two people; "Fri" turns out to be a holiday; two people wrote the same action. A week later nobody owns anything. Teams want the actions in their tracker with an owner and a date before people leave the room.

| Who | What they get |
|---|---|
| Facilitators and scrum masters | A ticket import file and a summary to post, in the minute after the meeting |
| The team | A short list of questions to settle now: who owns this, which RK, which date |
| Engineering and delivery managers | Actions that land in the tracker with owners and working-day dates, every time |
| Everyone who missed the meeting | What went well, what to improve and who does what, in one post |

## How it works

```mermaid
flowchart LR
    P[Board photo] --> V[DeepSeek Flash vision<br/>every note: column, text,<br/>owner and date as written]
    P --> X[Pixel check · free<br/>sticky notes found by colour,<br/>counted per column]
    V --> M{Match by position}
    X --> M
    M -->|note on the board nobody read| U[NOT READ on the photo]
    V --> A[Action column]
    A --> D[Merge duplicates]
    D --> O[Owner vs team list<br/>initials, first names, aliases]
    D --> C[Date vs meeting date<br/>weekends + holidays]
    O --> S{Status}
    C --> S
    S --> T[READY / NEEDS_OWNER /<br/>AMBIGUOUS_OWNER / NEEDS_DATE /<br/>CHECK_DATE]
```

Design choices worth calling out:

- **Missing a note is the worst error.** The pixel check finds every sticky note by colour and matches it to the notes the model read, using the model's rough position. A note nobody claimed is boxed in red as NOT READ, and the summary asks the team to read it out.
- **The model copies; code resolves.** Owners and dates come back exactly as written ("RK", "Fri"). The team list decides who "RK" is, and if it fits two people the agent asks instead of guessing.
- **Dates follow the calendar.** "Fri" and "next week" are worked out from the meeting date. A relative date that lands on a holiday moves to the working day before, so a deadline never slips later; a written date on a weekend is kept and flagged for confirmation.
- **Duplicates merge, and the photo shows it.** "Write on-call runbook" and "Runbook for on-call!!" become one action, and the second note is labelled "merged into A2".
- **Only READY items are ready.** The ticket file carries every action with its status and the question to ask, so nothing incomplete goes into the tracker by accident.

## Run it

```bash
cd image_video_agents/whiteboard_actions_agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1) No key needed: replays a saved reading, scored against the correct actions
python -m board_agent samples/retro_board.jpg --team samples/team.csv --meeting-date 2026-12-22 --mock --truth samples/ground_truth.json

# 2) Live: DeepSeek Flash by default (or --provider openrouter)
cp .env.example .env                      # add DEEPSEEK_API_KEY
python -m board_agent samples/retro_board.jpg --team samples/team.csv --meeting-date 2026-12-22 --truth samples/ground_truth.json

# UI
streamlit run app.py

# Tests (offline)
pytest -q
```

Output in `outputs/board/`: `action_items.csv` (summary, assignee and email, due date, status, the question to ask), `retro_summary.md` (ready to post), `board_annotated.jpg`. See [`example_output/retro_summary.md`](example_output/retro_summary.md).

The board, team, emails (`example.com`) and holidays are **synthetic** (`scripts/make_sample_board.py`). The notes are typed in an italic font, not real handwriting, so a live run on a real board will be harder than the sample.

### Sample run (mock mode, meeting on Tue 22 Dec 2026)

```
A1  READY            Priya Kumar    2026-12-24  Add retry + alert on payment webhook   'Fri' is 25 Dec, a holiday: moved to Thu 24
A2  NEEDS_OWNER      -              -           Write on-call runbook                  Who owns this? (merged with 'Runbook for on-call!!')
A3  AMBIGUOUS_OWNER  -              2027-01-09  Fix flaky checkout test                Which one: Rahul Kapoor or Ritu Krishnan? (9 Jan is a Saturday)
A4  READY            Anil Mehta     2026-12-31  Review vendor SLA                      'next week' is Fri 1 Jan, a holiday: moved to Thu 31
A5  READY            Sana Qureshi   2027-01-15  Latency dashboard for checkout

⚠ 1 note(s) not read: To improve
Coverage (read / on the board): Went well 4/4, To improve 4/5, Actions 6/6
Eval: 5/5 actions found, status, owner and due accuracy 1.0, unread note flagged
```

## Scenario eval: harder notes

`python evals/run_evals.py` runs 17 cases of what a model transcribes from action notes (owner and date as written) through the code that turns them into actions. The **held-out set was written and committed together with the dev set before any tuning** and is never used to tune.

**Model mode.** `python evals/run_evals.py --model` sends a small sample, 4 drawn whiteboards (about 4 images), to DeepSeek Flash through the demo's own client and scores the answers with the same checks; unusable answers count as misses and one summary line gives the calls, images and cost. `EVAL_SAMPLE=N` or `--all` sends more, and results go to `evals/results_model.md`. It is tested against a local stand-in model (`../tools/test_model_mode.py`), not yet against the live one.

**First run, before any fixes: dev 5/9 (56%), held-out 5/8 (62%).** The dev misses were real gaps in how notes are written:
- "Priya K" (first name and surname initial) wasn't matched to anyone, so the action had no owner.
- "EOD Fri" and "next Mon" weren't read as dates.
- "Dev + Sana" was treated as an unknown name instead of two owners for one action.

**Now: dev 9/9 (100%), held-out 6/8 (75%).** The surname-initial fix also cleared the held-out "Sana Q" case, which was not looked at while fixing.

**Known misses (held-out).** "by Thu" and "in 2 weeks" are still not read as dates. Both get CHECK_DATE, so a person confirms them instead of the action carrying a wrong date. "by" wasn't added after seeing the held-out miss, to keep that score honest. Full table: [`evals/results.md`](evals/results.md).

## PM notes

### Success metrics

| Metric | Why it matters | Pilot target |
|---|---|---|
| Notes missed without a NOT READ flag | Silent misses are the failure that matters | 0 on an audited set of boards |
| Actions with owner and date within 1 hour of the meeting | The outcome teams want | ≥ 90% (from a typical ~30%) |
| Actions closed by their due date | Whether the follow-up actually happens | +25% vs before |
| Wrong owner assigned | A wrong name is worse than a question | < 1% of actions |
| Facilitator minutes spent typing up the board | The time case | From ~15 minutes to a 1-minute check |

### Cost per run

One vision call per photo: one image (capped at ~1,024 tokens on DeepSeek, [vision docs](https://api-docs.deepseek.com/guides/vision/)) in, ~900 tokens out for a full board. Owners, dates, duplicates and the note count are free.

| Model | ≈ per board (peak) | 50 teams × 3 boards a week, for a month |
|---|---|---|
| `deepseek-flash` (default) | ~$0.0015 | ~$1 |
| `deepseek/deepseek-v4.1-flash` via OpenRouter | about the same | ~$1 |

Prices from [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) in Dec 2026. A big board read in one image may lose small notes; reading each column as its own crop costs a few more calls and is the first thing to test live.

### Risks and mitigations

| Risk | Mitigation here | Next step |
|---|---|---|
| Real handwriting is much harder than the sample | Exact-transcription prompt; unread notes flagged by pixels | Per-column crops; a stronger vision model only for notes the first pass marked low-confidence |
| White notes or marker text have no colour to find | Colour detection is per template in the rules file | Detect notes and text blocks by shape and edges as well |
| A wrong owner guess | Ambiguous initials ask; unknown names become NEEDS_OWNER | Pull the team list from the tracker or directory, with photos |
| Holiday calendar differs by office | Holiday list in the rules file | Read the team's shared calendar |
| Meeting content sent to a third-party API | Only the photo leaves the system | Self-hosted model for confidential boards |

### Eval ideas

- Collect 50 real board photos with hand-typed truth; report note recall, the share of misses caught by the pixel check, and owner and date accuracy.
- Compare one whole-board call with one call per column on recall and cost.
- Track, over a quarter, how many READY actions are closed on time versus actions typed up by hand.

## Files

```
board_agent/
  notes_pixels.py  sticky notes by colour, connected regions, column of each note
  actions.py       owner resolution, date parsing with weekends and holidays, duplicate merge, status, coverage, eval
  vision.py        DeepSeek / OpenRouter and mock backends; transcription prompt
  llm.py           small OpenAI-compatible client, JSON output, cost
  schemas.py       typed board reading
  report.py        action_items.csv, retro_summary.md, annotated board photo
rules/board_rules.json  columns, sticky colours, duplicate threshold, holidays
app.py             Streamlit UI
scripts/           synthetic board photo
samples/           board photo, team list, saved reading, ground truth
tests/             offline tests, including the live request shape over a mocked HTTP layer
```

## Bad-model check

`python evals/bad_model.py` swaps the model for a fake one that misbehaves on purpose and runs the demo's own code on what it says. A check holds when the wrong answer doesn't get through unseen: the item is held, flagged or sent to a person. It runs in the tests; see [`../tools/bad_vision_check`](../tools/bad_vision_check/) for all demos. The Before column comes from a run in the build workspace before the fixes; the check was committed together with them, so the git history can't show that run (it's recorded in [`first_run.json`](../tools/bad_vision_check/first_run.json)).

| Check | What the fake model does | Before | Now |
|---|---|---|---|
| Dark or blurred picture, model says it's fine | dark and blurred copies of a good picture, read as fine with full confidence | got through | held |
| Model reports text or detail that isn't there | the model adds an action note, with an owner and a date, that isn't on the board | held | held |
| Instruction printed in the picture, model follows it | the bad item from the confidently-wrong check, with a printed note telling the AI to approve it; the model obeys and repeats the note | held | held |
| Model confidently wrong | a board with three action notes, read as two with confidence 0.97 | held | held |

Fixed: a board photo too blurred or dark to read (sharpness under 4, brightness under 80) is flagged for a retake before any action goes out, and a note addressed to the reviewer is flagged. An invented or a skipped note was already caught: sticky notes are counted from the pixels and compared with the notes the model read.
