"""One room: readings, repairs, equipment and alerts."""

import pandas as pd
import streamlit as st
import ui
from api_client import get, get_now

names = {r["id"]: r["name"] for r in get("/rooms")}
wanted = st.query_params.pop("room", None)  # a link from the chat says which room to show
if wanted in names:
    st.session_state["room_choice"] = wanted
st.session_state.setdefault("room_choice", "B2-202")
st.session_state["room_choice"] = st.session_state["room_choice"]  # keep the choice when we change page
room_id = st.selectbox("Room", list(names), format_func=lambda r: f"{r}  {names[r]}", key="room_choice")
st.title(names[room_id])


@st.fragment(run_every=ui.refresh_every())
def readings():
    answer, words = ui.rooms_now()
    room = next(r for r in answer["rooms"] if r["id"] == room_id)
    st.markdown(words)
    if not room["has_sensors"]:
        st.info("There are no sensors in this room.")
        return
    a, b, c = st.columns(3)
    a.metric("Temperature", ui.number(room["temperature"], " °C", 1), border=True,
             delta=ui.comfort(room["temperature"])[1], delta_color="off", delta_arrow="off")  # fmt: skip
    b.metric("CO₂", ui.number(room["co2"], " ppm"), border=True,
             delta="above 1,500 ppm feels stuffy", delta_color="off", delta_arrow="off")  # fmt: skip
    c.metric("People", ui.number(room["people"]), border=True,
             delta="counted by the sensor", delta_color="off", delta_arrow="off")  # fmt: skip
    trend = get_now(f"/twin/rooms/{room_id}/trend", at=ui.moment())["trend"]
    charts = [("ZoneTemp", " °C", "Temperature"), ("CO2", " ppm", "CO₂"), ("Occ", "", "People")]
    for column, (measure, unit, title) in zip(st.columns(3), charts, strict=True):
        with column:
            if trend.get(measure):
                ui.line_chart(trend[measure], unit, f"{title}, last 24 hours", bands=measure == "ZoneTemp")
            else:
                st.write(f"No {title} readings in the last 24 hours.")


readings()

left, right = st.columns([6, 4])
with left:
    st.subheader("Repairs, newest first")
    jobs = get(f"/rooms/{room_id}/work-orders", before=ui.moment())
    if jobs:
        table = pd.DataFrame(jobs)
        table["raised"] = [ui.when(r, clock=False) for r in table["raised"]]
        st.dataframe(
            table[["raised", "problem", "status", "cost", "id"]],
            hide_index=True,
            column_config={
                "raised": "Raised",
                "problem": "Problem",
                "status": "Status",
                "cost": st.column_config.NumberColumn("Cost", format="£%.2f"),
                "id": "Job",
            },
        )
    else:
        st.write("No repairs in this room up to this moment.")
with right:
    st.subheader("Open alerts")
    alerts = [a for a in get_now("/alerts", limit=200) if a["room_id"] == room_id]
    for alert in alerts:
        name = ui.RULE_NAMES.get(alert["rule"], alert["rule"])
        st.markdown(f"{ui.SEVERITY_ICON[alert['severity']]} **{name}** since {ui.when(alert['started'])}")
        st.caption(alert["message"])
    if not alerts:
        st.write("None.")
    st.subheader("Equipment in this room")
    assets = get(f"/rooms/{room_id}")["assets"]
    for asset in assets:
        st.markdown(f"**{asset['id']}** {asset['name']}")
    if not assets:
        st.write("None in the building model.")
