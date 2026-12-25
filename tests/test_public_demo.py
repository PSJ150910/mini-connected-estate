"""Module 10 tests: on the public website visitors can look, but not change anything.

Run with:  uv run python -m pytest -v tests/test_public_demo.py
"""

import json
import sys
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
    """Free hosting: first no answer, then "not ready yet", then awake."""
    answers = [httpx.ConnectTimeout("asleep"), httpx.Response(503), httpx.Response(200, json={"public_demo": True})]
    answers.append(answers[-1])  # the last question gets the same good answer

    def reply(request):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(base_url="https://api.example", transport=httpx.MockTransport(reply))
    monkeypatch.setattr(api_client, "API_URL", "https://api.example")
    monkeypatch.setattr(api_client, "_client", lambda: client)
    monkeypatch.setattr(api_client.time, "sleep", lambda seconds: None)
    assert api_client.wait_for_api() == {"public_demo": True}
    assert not answers
