"""Estate overview: the whole campus in 3D. Most urgent things first."""

import streamlit as st
import ui
from api_client import get, get_now

st.title("Greenfield Academy")


@st.fragment(run_every=ui.refresh_every())
def overview():
    answer, words = ui.rooms_now()
    rooms = answer["rooms"]
    st.markdown(words)

    measured = [r for r in rooms if r["temperature"] is not None]
    hottest = max(measured, key=lambda r: r["temperature"], default=None)
    alerts = get_now("/alerts", limit=200)
    counts = get("/compliance")["counts"]
    quality = get("/quality")["buildings"]

    a, b, c, d = st.columns(4)
    a.metric("Hottest room", hottest["name"] if hottest else "no data", border=True,
             delta=ui.number(hottest["temperature"], " °C", 1) if hottest else None,
             delta_color="off", delta_arrow="off")  # fmt: skip
    b.metric("Open alerts", len(alerts), border=True,
             delta=f"{sum(x['severity'] == 'high' for x in alerts)} high priority",
             delta_color="off", delta_arrow="off")  # fmt: skip
    c.metric("Safety checks not in date", counts.get("overdue", 0) + counts.get("missing", 0), border=True,
             delta=f"{counts.get('overdue', 0)} overdue, {counts.get('missing', 0)} missing",
             delta_color="off", delta_arrow="off")  # fmt: skip
    worst = min(quality, key=quality.get, default=None)
    d.metric("Lowest data quality", f"{quality[worst]:.0f} / 100" if worst else "no report", border=True,
             delta=worst, delta_color="off", delta_arrow="off")  # fmt: skip

    model, details = st.columns([7, 3])
    with model:
        selected = ui.show_viewer(ui.temperature_styles(rooms, names=False), key="estate_viewer", height=430)
        ui.temperature_legend()
        st.caption("The buildings are drawn closer together than in real life, so they fit on the screen.")
    with details, st.container(border=True):
        if selected is None:
            st.subheader("Click a room")
            st.write("Click any room, or any box inside a room, to see its details here.")
        elif selected["kind"] == "room":
            ui.room_panel(selected["id"], rooms)
        else:
            ui.asset_panel(selected["id"])


overview()
