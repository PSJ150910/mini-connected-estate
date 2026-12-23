"""One building: its rooms, equipment and electricity."""

from datetime import timedelta

import pandas as pd
import streamlit as st
import ui
from api_client import get, get_now

buildings = {b["id"]: b["name"] for b in get("/buildings")}
building = st.selectbox("Building", list(buildings), format_func=lambda b: f"{b}  {buildings[b]}")
st.title(buildings[building])


@st.fragment(run_every=ui.refresh_every())
def rooms_section():
    answer, words = ui.rooms_now()
    rooms = [r for r in answer["rooms"] if r["building_id"] == building]
    st.markdown(words)
    model, details = st.columns([7, 3])
    with model:
        selected = ui.show_viewer(ui.temperature_styles(rooms), key="building_viewer", building=building)
        ui.temperature_legend()
    here = {r["id"] for r in rooms} | {a["id"] for a in get("/assets", building_id=building)}
    with details, st.container(border=True):
        if not selected or selected["id"] not in here:
            st.subheader("Click a room")
            st.write("Click any room or box to see its details here.")
        elif selected["kind"] == "room":
            ui.room_panel(selected["id"], rooms)
        else:
            ui.asset_panel(selected["id"])

    st.subheader("Rooms, hottest first")
    table = pd.DataFrame(rooms).sort_values("temperature", ascending=False, na_position="last")
    table["comfort"] = [
        ui.comfort(None if pd.isna(t) else t)[1] if has else "No sensor"
        for t, has in zip(table["temperature"], table["has_sensors"], strict=True)
    ]
    st.dataframe(
        table[["id", "name", "temperature", "comfort", "co2", "people"]],
        hide_index=True,
        column_config={
            "id": "Room",
            "name": "Name",
            "temperature": st.column_config.NumberColumn("Temperature", format="%.1f °C"),
            "comfort": "Comfort",
            "co2": st.column_config.NumberColumn("CO₂", format="%d ppm"),
            "people": st.column_config.NumberColumn("People", format="%d"),
        },
    )


rooms_section()

assets = get("/assets", building_id=building)
at = ui.moment()
if at:
    st.subheader("Electricity that day")
    for meter in (a for a in assets if a["asset_type"] == "MTR"):
        midnight = at.replace(hour=0, minute=0)
        points = get_now(f"/assets/{meter['id']}/readings", start=midnight, end=midnight + timedelta(days=1))
        if points:
            total = sum(p["value"] for p in points)
            ui.line_chart(
                points[::-1], " kWh", f"{meter['id']}: {total:,.0f} kWh in the day, every 15 minutes"
            )
        else:
            st.write(f"{meter['id']} sent no readings that day.")

st.subheader("Equipment")
st.dataframe(
    pd.DataFrame(assets)[["id", "name", "room_id"]],
    hide_index=True,
    column_config={"id": "Asset", "name": "What it is", "room_id": "Room"},
)
