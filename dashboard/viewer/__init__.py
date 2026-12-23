"""The 3D viewer as one Python function: campus_viewer(...).

The drawing happens in the browser (frontend/viewer.js). Python sends the IFC model and the
colours; the browser sends back which room or asset was clicked.
"""

from pathlib import Path

import streamlit.components.v1 as components

_viewer = components.declare_component("campus_viewer", path=str(Path(__file__).parent / "frontend"))


def campus_viewer(ifc_text, styles, selected=None, building=None, height=480, key="viewer"):
    """Draw the model. Returns the last click as {"id": "B2-202", "kind": "room", "n": ...} or None.

    styles: {"B2-202": {"color": "#f18a59", "label": "Library\\n27.9 °C", "tip": "..."}}
    building: "B2" shows only that building; None shows the whole campus
    """
    return _viewer(
        ifc_text=ifc_text,
        styles=styles,
        selected=selected,
        building=building,
        height=height,
        key=key,
        default=None,
    )
