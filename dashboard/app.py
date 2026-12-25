"""THE DASHBOARD: the screen a facilities manager looks at (the front end).

Needs the API running in another window:
    uv run python -m uvicorn api:app --app-dir src
Then:
    uv run streamlit run dashboard/app.py
and open http://localhost:8501
"""

from datetime import date, time

import streamlit as st
import ui
from api_client import get, get_now, wait_for_api

st.set_page_config(page_title="Greenfield Academy twin", page_icon="🏫", layout="wide")

# The public website (Module 10) has no real sensors, and visitors cannot change anything
st.session_state["public_demo"] = demo = wait_for_api()["public_demo"]

page = st.navigation(
    [
        st.Page("views/estate.py", title="Estate overview", icon="🏫", default=True),
        st.Page("views/chat.py", title="Ask the building", icon="💬"),
        st.Page("views/building.py", title="Building", icon="🏢"),
        st.Page("views/room.py", title="Room", icon="🚪"),
        st.Page("views/repairs.py", title="Repairs", icon="🔧"),
        st.Page("views/alerts.py", title="Alerts", icon="🚨"),
        st.Page("views/quality.py", title="Data quality", icon="✅"),
        st.Page("views/compliance.py", title="Compliance", icon="📜"),
        st.Page("views/handover.py", title="Handover", icon="🤝"),
    ]
)

# ---------------------------------------------------------------
# SIDEBAR: which moment do we look at? Same choice for every page.
# ---------------------------------------------------------------
# A cold Wednesday in March while the Library heating valve was stuck (hidden fault 1)
st.session_state.setdefault("time_mode", "Recorded")
st.session_state.setdefault("replay_day", date(2026, 3, 18))
st.session_state.setdefault("replay_time", time(11, 0))

with st.sidebar:
    st.radio(
        "Show me",
        ["Recorded", "Live"],
        key="time_mode",
        captions=[
            "Pick a day from the sensor history",
            "Simulated: a school week, played fast" if demo else "Needs the live stream (Module 5)",
        ],
    )
    if st.session_state["time_mode"] == "Recorded":
        status = (get if demo else get_now)("/twin/status")  # the days of the public demo never change
        st.date_input(
            "Day",
            key="replay_day",
            min_value=date.fromisoformat(status["history_start"][:10]),
            max_value=date.fromisoformat(status["history_end"][:10]),
            format="DD/MM/YYYY",
        )
        st.slider("Time (UTC)", time(0, 0), time(23, 45), key="replay_time")


@st.fragment(run_every=ui.alerts_every())
def alert_watch():
    """Runs by itself every few seconds on every page: pops up a message when an alert arrives."""
    alerts = (get if demo else get_now)("/alerts", limit=200)  # nor do its alerts
    newest = max((a["id"] for a in alerts), default=0)
    seen = st.session_state.setdefault("newest_alert_seen", newest)
    for alert in alerts:
        if alert["id"] > seen:
            st.toast(f"**{ui.RULE_NAMES.get(alert['rule'], alert['rule'])}**: {alert['message']}", icon="🚨")
    st.session_state["newest_alert_seen"] = max(newest, seen)
    st.markdown(f"🚨 **{len(alerts)} open alerts**")


with st.sidebar:
    st.divider()
    alert_watch()
    if demo:
        st.caption(
            "Public demo of a made-up school. "
            "[Code on GitHub](https://github.com/PSJ150910/mini-connected-estate)"
        )

page.run()
