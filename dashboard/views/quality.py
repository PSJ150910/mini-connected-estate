"""Data quality: can we trust the numbers? (Module 3)"""

import pandas as pd
import streamlit as st
import ui
from api_client import get

st.title("Data quality")
overview = get("/quality")
names = {b["id"]: b["name"] for b in get("/buildings")}
if not overview["checks"]:
    st.warning("No quality report yet. Run: uv run python src/quality_report.py")
    st.stop()
st.caption(f"100 = every check passed. Last checked {ui.when(overview['checked_at'])}.")

for column, (building, score) in zip(
    st.columns(len(overview["buildings"])), overview["buildings"].items(), strict=True
):
    word = "Good" if score >= 90 else "Needs work"
    column.metric(
        names[building], f"{score:.0f} / 100", word, delta_color="off", delta_arrow="off", border=True
    )

building = st.selectbox("Look closer at", list(names), format_func=names.get, index=1)
report = get(f"/quality/{building}")

st.subheader("Checks, worst first")
checks = pd.DataFrame(report["checks"]).sort_values("score")
checks["problems"] = checks["items"] - checks["passed"]
st.dataframe(
    checks[["rule", "score", "problems", "check_id"]],
    hide_index=True,
    column_config={
        "rule": st.column_config.TextColumn("What we check", width="large"),
        "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
        "problems": "Problems",
        "check_id": "Check",
    },
)

st.subheader("Every problem found")
issues = pd.DataFrame(report["issues"], columns=["check_id", "item", "detail"])
only = st.multiselect("Only these checks", sorted(issues["check_id"].unique()), placeholder="All checks")
if only:
    issues = issues[issues["check_id"].isin(only)]
st.dataframe(
    issues, hide_index=True, column_config={"check_id": "Check", "item": "Record", "detail": "What is wrong"}
)
