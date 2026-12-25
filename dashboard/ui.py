"""Things every page shares: colours, the chosen moment, and the 3D view.

Colour rule: a colour always MEANS something (a comfort band or a status), and there is
always a word or a number next to it, so colour-blind people can read the page too.
"""

import re
from datetime import UTC, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from api_client import get, get_now, model_text
from viewer import campus_viewer

GOOD, WARNING, SERIOUS, CRITICAL = "#0aac23", "#fbb315", "#f18a59", "#dc3c3d"
BLUE, GREY = "#257de0", "#c2c2c2"

# (below this many degrees, colour, words)
COMFORT_BANDS = [
    (18, BLUE, "Cold (below 18 °C)"),
    (25, GOOD, "Comfortable (18 to 25 °C)"),
    (28, WARNING, "Warm (25 to 28 °C)"),
    (float("inf"), CRITICAL, "Too hot (28 °C or more)"),
]
RULE_NAMES = {
    "TEMP-HIGH": "Room too warm",
    "DRIFT": "Room slowly warming",
    "ENERGY-HIGH": "Using too much electricity",
    "FLATLINE": "Sensor frozen",
    "SILENT": "Building not sending data",
    "ML-ODD": "Unusual pattern",
}
SEVERITY_ICON = {"high": "🔴", "medium": "🟠", "low": "🟡"}


def comfort(temperature):
    """Temperature -> (colour, words)."""
    if temperature is None:
        return GREY, "No reading"
    return next((colour, words) for limit, colour, words in COMFORT_BANDS if temperature < limit)


def number(value, unit="", digits=0):
    return "no data" if value is None else f"{value:,.{digits}f}{unit}"


def when(iso_text, clock=True):
    """'2026-03-18T11:00:00Z' -> '18 Mar 2026, 11:00'"""
    if not iso_text:
        return "never"
    moment = datetime.fromisoformat(str(iso_text))
    return f"{moment:%d %b %Y, %H:%M}" if clock else f"{moment:%d %b %Y}"


# ---------------------------------------------------------------
# WHICH MOMENT ARE WE LOOKING AT? (chosen in the sidebar, used by every page)
# ---------------------------------------------------------------
def moment():
    """None = live now. Otherwise the recorded moment chosen in the sidebar (UTC)."""
    if st.session_state.get("time_mode") == "Live":
        return None
    day, clock = st.session_state["replay_day"], st.session_state["replay_time"]
    return datetime.combine(day, clock, tzinfo=UTC)


def refresh_every():
    """Live pages ask again every few seconds. A recorded moment never changes, so no refresh."""
    if moment() is not None:
        return None
    return 5 if st.session_state.get("public_demo") else 3


def alerts_every():
    """Look for new alerts every 3 seconds. The public demo gets no new ones, so once a minute is enough."""
    return 60 if st.session_state.get("public_demo") else 3


def rooms_now():
    """All rooms at the chosen moment. Returns (answer from the API, words saying which moment)."""
    answer = get_now("/twin/rooms", at=moment())
    if answer["source"] == "live":
        newest = max((r["timestamp"] for r in answer["rooms"] if r["timestamp"]), default=None)
        return answer, f"🟢 **Live**, updating by itself. Sensor clock: {when(newest)}"
    if answer["source"] == "simulated":
        return answer, (
            f"🟢 **Live simulation**: a recorded school week, played fast (1 second = 3 minutes). "
            f"Sensor clock: {when(answer['at'])}"
        )
    if moment() is None:
        return answer, (
            f"⚪ **The live stream is not running**, so this is the last recorded moment: {when(answer['at'])}"
        )
    return answer, f"🕒 **Recorded data** from {when(answer['at'])}"


# ---------------------------------------------------------------
# THE 3D VIEW
# ---------------------------------------------------------------
def temperature_styles(rooms, names=True):
    """names=False writes only the temperature on each room, big enough to read from far away."""
    styles = {}
    for room in rooms:
        colour, words = comfort(room["temperature"])
        reading = number(room["temperature"], " °C", 1) if room["has_sensors"] else "no sensor"
        styles[room["id"]] = {
            "color": colour,
            "label": f"{room['name'] if names else ''}\n{reading}"
            if room["has_sensors"]
            else room["name"] * names,
            "tip": f"{room['id']} {room['name']}: {reading}" + (f", {words}" if room["temperature"] else ""),
            "faint": room["temperature"] is None,
        }
    for asset in get("/assets"):
        styles[asset["id"]] = {"tip": f"{asset['id']} {asset['name']}"}
    return styles


def show_viewer(styles, key, model="campus", ifc_text=None, building=None, height=480):
    """Draw the model and remember what was clicked in st.session_state['selected']."""
    # Streamlit keeps the viewer's last click under its key. It stays there on every rerun,
    # so act on each click only once (n = the time of the click).
    click = st.session_state.get(key)
    if click and click["n"] > st.session_state.get("last_click", 0):
        st.session_state["last_click"] = click["n"]
        st.session_state["selected"] = {"id": click["id"], "kind": click["kind"]}
    selected = st.session_state.get("selected")
    campus_viewer(
        ifc_text or model_text(model),
        styles,
        selected=selected["id"] if selected else None,
        building=building,
        height=height,
        key=key,
    )
    return selected


def legend(entries):
    dots = " &nbsp;&nbsp; ".join(
        f"<span style='color:{colour};font-size:1.3em;vertical-align:-2px'>■</span> {words}"
        for colour, words in entries
    )
    st.markdown(f"<small>{dots}</small>", unsafe_allow_html=True)


def temperature_legend():
    legend([(colour, words) for _, colour, words in COMFORT_BANDS] + [(GREY, "No data")])


# ---------------------------------------------------------------
# DETAILS OF ONE ROOM OR ASSET (the panel beside the 3D view)
# ---------------------------------------------------------------
def last_repair(jobs, empty):
    if not jobs:
        st.write(empty)
        return
    job = jobs[0]
    st.markdown(f"**{job['problem']}**")
    st.caption(
        f"{job['id']} · raised {when(job['raised'], clock=False)} · {job['status']} · {job['contractor']}"
    )


def room_panel(room_id, rooms):
    room = next(r for r in rooms if r["id"] == room_id)
    st.subheader(f"{room['name']}")
    st.caption(f"Room {room['id']}")
    if room["has_sensors"]:
        st.metric("Temperature", number(room["temperature"], " °C", 1))
        st.caption(comfort(room["temperature"])[1])
        st.write(f"CO₂ **{number(room['co2'], ' ppm')}** · People **{number(room['people'])}**")
    else:
        st.info("There are no sensors in this room.")
    st.markdown("##### Last repair")
    last_repair(get("/rooms/" + room_id + "/work-orders", before=moment()), "No repairs in this room yet.")
    if st.button("Open the full room page", type="primary", width="stretch"):
        st.session_state["room_choice"] = room_id
        st.switch_page("views/room.py")


def asset_panel(asset_id):
    about = get(f"/assets/{asset_id}")
    st.subheader(asset_id)
    st.caption(f"{about['asset']['name']} · in room {about['asset']['room_id']}")
    st.markdown("##### Last repair")
    at = moment()
    jobs = [
        j
        for j in about["work_orders"]
        if not (at and j["raised"]) or datetime.fromisoformat(j["raised"]) <= at
    ]
    last_repair(jobs, "No repairs for this equipment yet.")
    st.markdown("##### Documents")
    show_documents(about["documents"])


def show_documents(documents):
    from api_client import document_url

    if not documents:
        st.write("No documents on file.")
    for doc in documents:
        name = doc.get("id") or doc["file"]
        st.markdown(f"📄 [{name}]({document_url('/documents/' + name).replace(' ', '%20')})")


# ---------------------------------------------------------------
# SOURCES: an API address (data for programs) -> the dashboard page that shows it to people
# ---------------------------------------------------------------
SOURCE_PAGES = [
    (r"/compliance", "compliance", None),
    (r"/alerts", "alerts", None),
    (r"/alerts/(\d+)/context", "alerts", "alert"),
    (r"/work-orders", "repairs", None),
    (r"/(?:assets|rooms)/([^/]+)/work-orders", "repairs", "place"),
    (r"/rooms/([^/]+)", "room", "room"),
    (r"/twin/rooms", "estate", None),
    (r"/assets", "building", None),
    (r"/quality", "quality", None),
]


def source_page(path):
    """'/assets/AHU-02/work-orders' -> ('views/repairs.py', {'place': 'AHU-02'}). None if no page shows it."""
    for pattern, page, parameter in SOURCE_PAGES:
        match = re.fullmatch(pattern, path or "")
        if match:
            return f"views/{page}.py", {parameter: match[1]} if parameter else {}
    return None


# ---------------------------------------------------------------
# CHARTS
# ---------------------------------------------------------------
def line_chart(points, unit, title, bands=False):
    """One measure over time. One line, so no legend: the title says what it is."""
    frame = pd.DataFrame(points)
    figure = go.Figure(
        go.Scatter(
            x=pd.to_datetime(frame["timestamp"]),
            y=frame["value"],
            mode="lines",
            line={"color": BLUE, "width": 2},
            hovertemplate="%{x|%d %b %H:%M}<br><b>%{y:,.1f}" + unit + "</b><extra></extra>",
        )
    )
    if bands:
        figure.add_hline(
            y=25,
            line={"color": GREY, "width": 1, "dash": "dot"},
            annotation_text="warm above 25 °C",
            annotation_position="bottom left",
        )
    figure.update_layout(
        title={"text": title, "font": {"size": 15}},
        height=260,
        margin={"l": 10, "r": 10, "t": 40, "b": 10},
        hovermode="x",
        yaxis={"ticksuffix": unit, "gridcolor": "#e7e7e7"},
        xaxis={"showgrid": False},
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
