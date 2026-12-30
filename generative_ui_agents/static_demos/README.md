# Recorded runs (no server)

A static, clickable version of five featured demos, for visitors who won't clone and run anything. Each one is a **recorded offline run**: `build.py` drives the real app in mock mode (no model), exactly as the tests do, and saves every reply and every A2UI message. `play.html` replays them through the same renderer the live demos use (`kit/renderer.js` is a copy of `a2ui_kit/web/renderer.js`), so what you see is the real output, step by step. Only the recorded next step can play; pressing any other button says so.

| Demo | Steps |
|---|---|
| [Roadmap planner](../roadmap_planner_agent) | Plan, pin SSO, lose a Mobile engineer, defer the API, approve |
| [Experiment readout](../experiment_readout_agent) | The checkout test, the pricing test that fails its sample-ratio check, "can we ship it now?" |
| [Bank reconciliation](../bank_reconciliation_agent) | Start (streamed), pause, three corrections, resume to the end |
| [Workspace composer](../workspace_composer_agent) | Escalation desk, assign, an orders chart |
| [Incident war room](../incident_war_room_agent) | Alerts, declare, rollback, advance the clock, redraft the status page |

The landing page (`index.html`) says what the project is, suggests the roadmap planner first, and links each demo to both its recorded run and its code. Below them, **the other four themes** (voice, computer use, image and video, agent skills) get two featured demos each, with the score from that demo's own README and a link to its code. Their pictures are web-size copies in `img/themes/`, made by `make_theme_images.py` from the images in those folders, which are left unchanged; the skills show a few lines of their real output instead. The whole site is kept under 15 MB (a test checks). Pasted into LinkedIn or Slack, either page shows a title, a one-line description and `img/og.png` (1200 × 627, drawn by `make_og.py`). The preview image uses an absolute link to the file on GitHub, because link previews ignore relative paths.

## Look at it locally

```bash
cd generative_ui_agents/static_demos
python -m http.server 8130
```

Open http://localhost:8130. It needs a web server (browsers block `fetch` from `file://`), but nothing beyond static files. Charts load Vega from a CDN; without it, chart blocks say so and the data is still in the tables.

## Publish it

The folder is self-contained, so GitHub Pages can serve it as is. If Pages serves this repository's `main` branch from the root, the site is at `/generative_ui_agents/static_demos/`. Turning Pages on is a repository setting, so it's left to the owner.

## Keep it current

```bash
cd generative_ui_agents/static_demos
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # viewing the recordings needs none of this; rebuilding them runs the demos
python build.py            # re-record every session and refresh the kit copy and screenshots
python build.py --check    # what CI runs: fails if any recording or copy is out of date
```

**Tested:** served from a plain `python -m http.server` and driven in headless Chromium at 1280 px and 390 px: the gallery's five cards, the theme section and every image, every session played to the end, the recorded-run note on a wrong button, the right row's button playing the next step, no sideways scrolling, no console errors. **Not tested:** on GitHub Pages itself, since Pages isn't turned on.
