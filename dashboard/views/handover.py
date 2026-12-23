"""Handover: does the building model hold everything the maintenance team needs? (Module 7)"""

import pandas as pd
import streamlit as st
import ui
from api_client import get, model_text, validate_model

st.title("Handover")
st.caption(
    "Checks a building model (IFC) against our handover requirements. A red box in 3D is an incomplete asset."
)

choice = st.radio(
    "Which model?",
    ["Contractor's model", "Module 1 model (no equipment data)", "Upload my own"],
    horizontal=True,
)
if choice == "Upload my own":
    upload = st.file_uploader("IFC file", type="ifc")
    if upload is None:
        st.stop()
    file_name, ifc_text = upload.name, upload.getvalue().decode("utf-8", errors="replace")
else:
    name = "handover" if choice.startswith("Contractor") else "campus"
    file_name, ifc_text = f"{name}.ifc", model_text(name)

report = validate_model(file_name, ifc_text)
failures = pd.DataFrame(report["failures"], columns=["asset", "req_id", "requirement", "reason", "global_id"])
if report["verdict"] == "PASS":
    st.success(f"**PASS.** All {report['assets_total']} assets are complete.")
else:
    st.error(f"**FAIL.** {len(failures)} things to fix before we can accept this model.")
a, b = st.columns(2)
a.metric("Complete assets", f"{report['assets_passed']} of {report['assets_total']}", border=True)
b.metric("Checks passed", f"{report['checks_passed']} of {report['checks_total']}", border=True)

styles = {r["id"]: {"color": ui.GREY, "tip": f"{r['id']} {r['name']}", "faint": True} for r in get("/rooms")}
for asset in get("/assets"):
    gaps = failures[failures["asset"] == asset["id"]]
    words = f"{len(gaps)} to fix" if len(gaps) else "complete"
    styles[asset["id"]] = {
        "color": ui.CRITICAL if len(gaps) else ui.GOOD,
        "tip": f"{asset['id']} {asset['name']}: {words}",
    }


@st.fragment
def model_view():
    model, details = st.columns([7, 3])
    with model:
        selected = ui.show_viewer(styles, key="handover_viewer", ifc_text=ifc_text)
        ui.legend([(ui.GOOD, "Complete"), (ui.CRITICAL, "Something to fix")])
    with details, st.container(border=True):
        if not selected or selected["kind"] != "asset":
            st.subheader("Click a box")
            st.write("Click a red box to see what is missing from that asset.")
            return
        st.subheader(selected["id"])
        gaps = failures[failures["asset"] == selected["id"]]
        for gap in gaps.itertuples():
            st.markdown(f"❌ **{gap.requirement}**: {gap.reason}")
        if gaps.empty:
            st.markdown("✅ Complete. Nothing to fix.")


model_view()

if len(failures):
    st.subheader("Everything to fix")
    st.dataframe(
        failures[["asset", "requirement", "reason", "req_id"]],
        hide_index=True,
        height="content",
        column_config={"asset": "Asset", "requirement": "Data", "reason": "Problem", "req_id": "Rule"},
    )
