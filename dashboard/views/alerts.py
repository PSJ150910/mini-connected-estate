"""Alerts: the live feed. New alerts appear by themselves, no refresh needed."""

from datetime import UTC, datetime

import pandas as pd
import streamlit as st
import ui
from api_client import close_alert, get_now

if "alert" in st.query_params:  # a link from the chat says which alert to explain
    st.session_state["open_alert"] = int(st.query_params.pop("alert"))

st.title("Alerts")
st.caption("Newest first. A new alert appears at the top by itself. Click Why? to see its cause.")


@st.dialog("Close this alert")
def close_dialog(alert):
    st.write(alert["message"])
    note = st.text_input("What did you find or do?", placeholder="Valve replaced by ABC Mechanical")
    if st.button("Close the alert", type="primary", disabled=not note.strip()):
        close_alert(alert["id"], note.strip())
        st.session_state.pop("open_alert", None)
        st.rerun()


def show_context(alert_id):
    context = get_now(f"/alerts/{alert_id}/context")
    alert = context["alert"]
    st.subheader(ui.RULE_NAMES.get(alert["rule"], alert["rule"]))
    st.write(alert["message"])
    st.markdown("##### What probably caused it")
    for s in context["suspects"]:
        tag = f" {s['asset_id']}" if s["asset_id"] and s["asset_id"] not in s["name"] else ""
        st.markdown(f"- **{s['name']}{tag}** ({s['likelihood']} likelihood). {s['why']}")
    st.markdown("##### Evidence")
    for line in context["evidence"]:
        st.markdown(f"- {line}")
    if alert["extra_kwh"]:
        cost = context["cost"]
        st.markdown(
            f"##### What it costs\n{cost['extra_kwh']:,.0f} kWh wasted, about £{cost['extra_cost_gbp']:,.2f} "
            f"and {cost['extra_co2_kg']:,.0f} kg of CO₂"
        )
    if context["work_orders"]:
        st.markdown("##### Repair history, most related first")
        jobs = pd.DataFrame(context["work_orders"])
        jobs["raised"] = [ui.when(r, clock=False) for r in jobs["raised"]]
        jobs["where"] = jobs["asset_id"].fillna(jobs["room_id"])
        st.dataframe(jobs[["raised", "where", "problem", "status"]], hide_index=True)
    st.markdown("##### Manuals")
    ui.show_documents(context["manuals"])


@st.fragment(run_every=ui.alerts_every())
def feed():
    alerts = get_now("/alerts", limit=200)
    if not alerts:
        st.success("No open alerts.")
        return
    for column, (level, icon) in zip(st.columns(3), ui.SEVERITY_ICON.items(), strict=True):
        column.metric(f"{icon} {level.capitalize()}", sum(x["severity"] == level for x in alerts), border=True)
    left, right = st.columns([5, 5])
    left.subheader("What needs action")
    right.subheader("Why it happened")
    open_id = st.session_state.get("open_alert", alerts[0]["id"])
    with left:
        for alert in alerts:
            age = (datetime.now(UTC) - datetime.fromisoformat(alert["raised_at"])).total_seconds()
            with st.container(border=True):
                badge = " :green-badge[NEW]" if alert["source"] == "live" and age < 300 else ""
                name = ui.RULE_NAMES.get(alert["rule"], alert["rule"])
                st.markdown(f"{ui.SEVERITY_ICON[alert['severity']]} **{name}** ({alert['severity']}){badge}")
                st.write(alert["message"])
                where = alert["room_id"] or alert["asset_id"] or alert["building_id"]
                kind = "live stream" if alert["source"] == "live" else "history check"
                st.caption(
                    f"Alert {alert['id']} · {where} · started {ui.when(alert['started'])} · from the {kind}"
                )
                why, close, _ = st.columns([2, 2, 3])
                if why.button("Why?", key=f"why{alert['id']}", width="stretch"):
                    st.session_state["open_alert"] = open_id = alert["id"]
                if not st.session_state.get("public_demo") and close.button("Close", key=f"close{alert['id']}", width="stretch"):
                    close_dialog(alert)
    with right, st.container(border=True):
        show_context(open_id if any(a["id"] == open_id for a in alerts) else alerts[0]["id"])


feed()
