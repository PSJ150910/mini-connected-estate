"""Module 10 tests: on the public website visitors can look, but not change anything.

Run with:  uv run python -m pytest -v tests/test_public_demo.py
"""

import json
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "dashboard")]
import api_client
import ui

import api
from models import Alert


@pytest.fixture
def client(monkeypatch):
    """The API with an empty database in memory that holds one open alert."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add(Alert(id=1, rule="TEMP-HIGH", severity="high", source="history", message="Too hot",
                          building_id="B1", raised_at=now, started=now, ended=now, readings=1))  # fmt: skip
        session.commit()
    monkeypatch.setattr(api, "engine", engine)
    return TestClient(api.app)


def test_health_says_ok(client):
    assert client.get("/health").json() == {"status": "ok", "rooms": 0, "public_demo": False}


def test_visitors_cannot_close_an_alert(client, monkeypatch):
    monkeypatch.setattr(api, "PUBLIC_DEMO", True)
    assert client.post("/alerts/1/close").status_code == 403
    assert client.get("/alerts/1").json()["status"] == "open"


def test_on_the_laptop_an_alert_can_be_closed(client):
    assert client.post("/alerts/1/close").json()["status"] == "closed"


def test_too_big_uploads_are_refused(client, monkeypatch):
    monkeypatch.setattr(api, "MAX_IFC_MB", 1)
    answer = client.post("/handover/validate", files={"file": ("big.ifc", b"x" * (1024 * 1024 + 1))})
    assert answer.status_code == 413


def test_saved_answers_have_readable_sources():
    saved = json.loads((ROOT / "dashboard" / "saved_answers.json").read_text(encoding="utf-8"))
    assert len(saved["answers"]) == 6
    for item in saved["answers"]:
        assert item["content"] and item["steps"]
        for source in item["sources"]:
            assert source["path"].startswith("/documents/") or ui.source_page(source["path"])


def test_dashboard_waits_for_a_sleeping_api(monkeypatch):
    """Free hosting: first no answer, then "not ready yet", then a "please wait" page, then awake."""
    please_wait = httpx.Response(200, text="<html>Your service is waking up</html>")
    awake = httpx.Response(200, json={"public_demo": True})
    answers = [httpx.ConnectTimeout("asleep"), httpx.Response(503), please_wait, awake]

    def reply(request):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(base_url="https://api.example", transport=httpx.MockTransport(reply))
    monkeypatch.setattr(api_client, "API_URL", "https://api.example")
    monkeypatch.setattr(api_client, "_client", lambda: client)
    monkeypatch.setattr(api_client.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(api_client, "keep_api_awake", lambda: None)
    monkeypatch.setattr(api_client, "_awake", {"until": 0.0, "answer": None})
    assert api_client.wait_for_api() == {"public_demo": True}
    assert not answers
    assert api_client.wait_for_api() == {"public_demo": True}  # from memory: there are no answers left


def test_the_api_may_sleep_only_at_night():
    assert api_client.is_daytime(datetime(2026, 12, 26, 0, 45, tzinfo=UTC))  # 06:15 in India
    assert not api_client.is_daytime(datetime(2026, 12, 25, 19, 0, tzinfo=UTC))  # 00:30 in India


def test_the_website_installs_the_same_versions():
    """dashboard/requirements.txt is the short list for Streamlit. It must agree with uv.lock."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    versions = {p["name"]: p.get("version") for p in lock["package"]}
    lines = (ROOT / "dashboard" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pins = [line.split("==") for line in lines if line and not line.startswith("#")]
    assert len(pins) >= 5
    for name, version in pins:
        assert versions[name] == version
