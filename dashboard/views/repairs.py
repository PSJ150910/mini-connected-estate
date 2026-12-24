"""Repairs: every job from the repair system (CAFM), for people to read.

Same layout as Compliance and Alerts: totals, then what needs action, then the full list."""

import pandas as pd
import streamlit as st
from api_client import get, get_now

names = {x["id"]: x["name"] for x in get("/assets") + get("/rooms")}
wanted = st.query_params.pop("place", None)  # a link from the chat says which place to show
if wanted in names:
    st.session_state["repairs_place"] = wanted

st.title("Repairs")
place = st.selectbox(
    "Show repairs for", list(names), index=None, format_func=lambda p: f"{p}  {names[p]}",
    placeholder="The whole campus (choose one piece of equipment or room)", key="repairs_place",
)  # fmt: skip

jobs = pd.DataFrame(get_now("/work-orders", limit=5000))
jobs["place"] = jobs["asset_id"].fillna(jobs["room_id"])
if place:
    jobs = jobs[jobs["place"] == place]
jobs["where"] = [f"{p}  {names.get(p, '')}" if isinstance(p, str) else "not known" for p in jobs["place"]]
for column in ("raised", "completed"):  # real dates, so a click on the column title sorts them correctly
    jobs[column] = pd.to_datetime(jobs[column], format="ISO8601")
urgent = jobs["priority"].str[:2].isin(["P1", "P2"])
waiting = jobs["status"].isin(["Open", "On Hold"])

COLUMNS = {
    "where": "Equipment or room",
    "problem": "Problem",
    "priority": "Priority",
    "status": "Status",
    "raised": st.column_config.DateColumn("Raised", format="D MMM YYYY"),
    "completed": st.column_config.DateColumn("Finished", format="D MMM YYYY"),
    "id": "Job",
}

totals = [
    ("🔴 Urgent, not finished", (waiting & urgent).sum()),
    ("🟠 Other, not finished", (waiting & ~urgent).sum()),
    ("🟢 Completed", (jobs["status"] == "Completed").sum()),
    ("⚪ Cancelled", (jobs["status"] == "Cancelled").sum()),
]
for column, (label, count) in zip(st.columns(4), totals, strict=True):
    column.metric(label, int(count), border=True)

st.subheader("What needs action")
if waiting.any():
    st.caption("Most urgent first, then the ones waiting longest.")
    todo = jobs[waiting].assign(rank=jobs["priority"].str[:2]).sort_values(["rank", "raised"])
    st.dataframe(todo[["where", "problem", "priority", "status", "raised", "id"]], hide_index=True, column_config=COLUMNS)
else:
    st.success("Nothing is waiting.")

st.subheader("All repairs")
st.caption("Newest first. Click a column title to sort.")
st.dataframe(jobs[["where", "problem", "status", "raised", "completed", "id"]], hide_index=True, column_config=COLUMNS)
