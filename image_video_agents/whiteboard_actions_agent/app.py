"""Streamlit UI: whiteboard or sticky-note photo to owned, dated action items.

    streamlit run app.py
"""
from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path

import streamlit as st

from board_agent.actions import READY, load_rules, load_team, process_board
from board_agent.llm import pick_provider
from board_agent.report import ask, write_reports
from board_agent.vision import MockVision, default_live_vision

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).parent
S = ROOT / "samples"
st.set_page_config(page_title="Whiteboard to action items", page_icon="🗒️", layout="wide")
st.title("🗒️ Whiteboard to action items")
st.caption("Reads every note on the board, resolves owners against the team list and dates against the "
           "calendar, and lists what still needs an answer before the meeting ends.")

provider = pick_provider()
mode = st.sidebar.radio("Mode", ["Mock (no key)", "Live"], index=1 if provider in ("deepseek", "openrouter") else 0)
use_sample = st.sidebar.checkbox("Use the sample retro board", value=True)
meeting = st.sidebar.date_input("Meeting date", value=date(2026, 12, 22) if use_sample else date.today())
photo_up = team_up = None
if not use_sample:
    photo_up = st.file_uploader("Board photo", type=["jpg", "jpeg", "png"])
    team_up = st.file_uploader("Team CSV (name,initials,email,aliases)", type=["csv"])

if st.button("Read the board", type="primary"):
    if mode.startswith("Mock") and not use_sample:
        st.error("Mock mode replays a saved reading for the sample only. Switch to Live for your own board.")
        st.stop()
    photo, team_csv = S / "retro_board.jpg", S / "team.csv"
    if not use_sample:
        if not photo_up or not team_up:
            st.error("Upload a board photo and a team CSV.")
            st.stop()
        tmp = Path(tempfile.mkdtemp())
        photo, team_csv = tmp / photo_up.name, tmp / "team.csv"
        photo.write_bytes(photo_up.getbuffer())
        team_csv.write_bytes(team_up.getbuffer())
    vision = MockVision(S / "mock_readings.json") if mode.startswith("Mock") else default_live_vision()
    with st.spinner("Reading notes…"):
        res = process_board(photo, load_team(team_csv), meeting, vision, load_rules(ROOT / "rules" / "board_rules.json"))
        paths = write_reports(res, photo, meeting, tempfile.mkdtemp())
    for fl in res.flags:
        st.error(f"Check before sending: {fl}")
    if res.unread:
        st.warning(f"{len(res.unread)} note(s) on the board were not read. They are marked NOT READ on the photo.")
    m = st.columns(3)
    m[0].metric("Actions", len(res.actions))
    m[1].metric("Ready", sum(a.status == READY for a in res.actions))
    m[2].metric("Need an answer", sum(a.status != READY for a in res.actions))
    left, right = st.columns([3, 2])
    left.image(str(paths["board"]))
    for a in res.actions:
        who = a.owner.name if a.owner else "no owner"
        due = f"{a.due:%a %d %b}" if a.due else "no date"
        right.markdown(f"**{a.item_id} · {a.summary}**  \n{who} · {due} · `{a.status}`"
                       + (f"  \n❓ {ask(a)}" if a.status != READY else ""))
    st.download_button("Ticket import CSV", paths["tickets"].read_bytes(), "action_items.csv")
