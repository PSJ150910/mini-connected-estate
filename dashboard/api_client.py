"""The only file that talks to the API (the back end).

Pages never open the database themselves. They ask the API, exactly like a phone app would.
"""

import os
import time
from datetime import datetime

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").rstrip("/")
# In Docker the dashboard and your browser reach the API under different addresses
PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL", API_URL)
WAKE_UP_SECONDS = 180  # free hosting puts the API to sleep; waking it takes about a minute


@st.cache_resource
def _client():
    return httpx.Client(base_url=API_URL, timeout=30)


def _ask(method, path, **kwargs):
    try:
        answer = _client().request(method, path, **kwargs)
        answer.raise_for_status()
        return answer
    except httpx.TransportError:
        st.error("**The API is not answering.** Start it in another Ubuntu window, then refresh this page:")
        st.code("uv run python -m uvicorn api:app --app-dir src", language="bash")
        st.stop()
    except httpx.HTTPStatusError as error:
        st.error(f"The API said no to `{path}`: {error.response.status_code} {error.response.text[:300]}")
        st.stop()


def wait_for_api():
    """Call this first. Returns the API's /health answer, and waits if a hosted API is still asleep."""
    if API_URL.startswith("https://"):
        give_up = time.monotonic() + WAKE_UP_SECONDS
        with st.spinner("Waking up the free server. This takes about a minute..."):
            while time.monotonic() < give_up:
                try:
                    if _client().get("/health", timeout=15).is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(2)
    return get_now("/health")


def get_now(path, **params):
    """Ask the API right now, no memory. For things that change by the second."""
    params = {k: v.isoformat() if isinstance(v, datetime) else v for k, v in params.items() if v is not None}
    return _ask("GET", path, params=params).json()


@st.cache_data(ttl=300, show_spinner=False)
def get(path, **params):
    """Ask the API, and remember the answer for 5 minutes. For things that rarely change."""
    return get_now(path, **params)


@st.cache_data(ttl=300, show_spinner=False)
def model_text(name):
    """A building model as IFC text, for the 3D viewer. name = campus or handover."""
    return _ask("GET", f"/models/{name}").text


@st.cache_data(show_spinner="Checking the model against the handover requirements...")
def validate_model(file_name, ifc_text):
    """Send an IFC model to the Module 7 check."""
    files = {"file": (file_name, ifc_text.encode("utf-8"))}
    return _ask("POST", "/handover/validate", files=files).json()


def close_alert(alert_id, note):
    return _ask("POST", f"/alerts/{alert_id}/close", params={"note": note}).json()


def document_url(path):
    """The browser opens PDFs straight from the API."""
    return f"{PUBLIC_API_URL}{path}" if path else None
