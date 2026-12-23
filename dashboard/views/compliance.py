"""Compliance: is every legal safety check in date? (Module 6)"""

import pandas as pd
import streamlit as st
import ui
from api_client import document_url, get

WORDS = {
    "missing": "⚫ Missing",
    "overdue": "🔴 Overdue",
    "due_soon": "🟠 Due soon",
    "in_date": "🟢 In date",
    "n/a": "not needed",
}

st.title("Compliance")
register = get("/compliance")
st.caption(f"The legal safety checks, as of today ({ui.when(register['as_of'], clock=False)}).")

for column, status in zip(st.columns(4), ["missing", "overdue", "due_soon", "in_date"], strict=True):
    column.metric(WORDS[status], register["counts"].get(status, 0), border=True)

st.subheader("What needs action")
names = {b["id"]: b["name"] for b in get("/buildings")}
items = pd.DataFrame(register["items"])
order = {"missing": 0, "overdue": 1, "due_soon": 2, "in_date": 3}
items = items.sort_values(by=["status", "days_left"], key=lambda c: c.map(order) if c.name == "status" else c)
if not st.toggle("Also show checks that are in date"):
    items = items[items["status"] != "in_date"]
items["status"] = items["status"].map(WORDS)
items["building"] = items["building_id"].map(names)
items["pdf"] = [document_url(p).replace(" ", "%20") if isinstance(p, str) else None for p in items["pdf"]]
st.dataframe(
    items[["status", "type_name", "entity_id", "building", "due", "days_left", "pdf"]],
    hide_index=True,
    column_config={
        "status": "Status",
        "type_name": "Check",
        "entity_id": "For",
        "building": "Building",
        "due": "Due",
        "days_left": st.column_config.NumberColumn("Days left", format="%d"),
        "pdf": st.column_config.LinkColumn("Certificate", display_text="Open PDF"),
    },
)

st.subheader("The whole estate at a glance")
grid = get("/compliance/matrix")
types = {t["code"]: t["name"] for t in get("/compliance/types")}
matrix = pd.DataFrame(grid["matrix"]).rename(columns=names, index=types)
st.dataframe(matrix.map(WORDS.get), height="content")
percent = grid["compliance_percent"]
st.caption("In date: " + ", ".join(f"{names[b]} {p:.0f}%" for b, p in percent.items()))
