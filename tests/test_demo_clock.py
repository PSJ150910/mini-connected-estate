"""Module 10 tests: the simulated "live" readings of the public website.

Run with:  uv run python -m pytest -v tests/test_demo_clock.py
"""

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import api
import demo_clock
from models import LiveReading, Reading

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
WEEK = demo_clock.DAYS * demo_clock.STEPS_PER_DAY * demo_clock.SECONDS_PER_STEP  # real seconds


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_the_whole_week_is_school_hours():
    shown = {demo_clock.moment(NOW + timedelta(seconds=s)) for s in range(0, WEEK, demo_clock.SECONDS_PER_STEP)}
    assert len(shown) == 5 * 14 * 4
    assert all(m.weekday() < 5 and 6 <= m.hour < 20 and m.minute % 15 == 0 for m in shown)


def test_time_moves_and_then_starts_again():
    first = demo_clock.moment(NOW)
    assert demo_clock.moment(NOW + timedelta(seconds=5)) != first
    assert demo_clock.moment(NOW + timedelta(seconds=WEEK)) == first


def test_the_website_says_simulated_never_live(session, monkeypatch):
    monkeypatch.setattr(api, "PUBLIC_DEMO", True)
    at, source = api.choose_moment(session, None)
    assert source == "simulated" and at >= demo_clock.MONDAY


def test_a_chosen_day_is_still_recorded(session, monkeypatch):
    monkeypatch.setattr(api, "PUBLIC_DEMO", True)
    assert api.choose_moment(session, NOW) == (NOW, "recorded")


def test_the_laptop_does_not_simulate(session):
    session.add(Reading(sensor_id="S1", timestamp=NOW, value=1.0))
    session.commit()
    assert api.choose_moment(session, None) == (NOW, "recorded")
    session.add(LiveReading(sensor_id="S1", received_at=datetime.now(UTC), timestamp=NOW, value=2.0))
    session.commit()
    assert api.choose_moment(session, None) == (None, "live")
