"""Module 8 tests: the small rules behind the dashboard.

Run with:  uv run python -m pytest -v tests/test_dashboard.py
"""

import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "dashboard")]
import ui

from api import latest_value
from models import LiveReading, Reading

NOW = datetime.now(UTC)


@pytest.mark.parametrize(
    ("temperature", "words"),
    [(17.9, "Cold"), (18, "Comfortable"), (24.9, "Comfortable"), (25, "Warm"), (28, "Too hot"), (None, "No reading")],
)
def test_comfort_band_edges(temperature, words):
    assert ui.comfort(temperature)[1].startswith(words)


def test_missing_number_is_never_shown_as_zero():
    assert ui.number(None, " °C", 1) == "no data"
    assert ui.number(0, " ppm") == "0 ppm"


def test_dates_are_easy_to_read():
    assert ui.when("2026-03-18T11:00:00Z") == "18 Mar 2026, 11:00"
    assert ui.when(None) == "never"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_recorded_value_is_the_newest_before_the_moment(session):
    for minutes, value in [(30, 20.0), (15, 21.0), (-15, 99.0)]:  # 99 is in the future
        session.add(Reading(sensor_id="S1", timestamp=NOW - timedelta(minutes=minutes), value=value))
    session.commit()
    assert latest_value(session, "S1", NOW, live=False).value == 21.0


def test_old_values_do_not_count_as_current(session):
    session.add(Reading(sensor_id="S1", timestamp=NOW - timedelta(hours=2), value=20.0))
    session.add(LiveReading(sensor_id="S1", received_at=NOW - timedelta(minutes=5), timestamp=NOW, value=20.0))
    session.commit()
    assert latest_value(session, "S1", NOW, live=False) is None
    assert latest_value(session, "S1", NOW, live=True) is None


@pytest.mark.parametrize(
    ("path", "page"),
    [
        ("/work-orders", ("views/repairs.py", {})),
        ("/assets/AHU-02/work-orders", ("views/repairs.py", {"place": "AHU-02"})),
        ("/alerts/1/context", ("views/alerts.py", {"alert": "1"})),
        ("/rooms/B2-202", ("views/room.py", {"room": "B2-202"})),
        ("/documents/FRA admin.pdf", None),
    ],
)
def test_sources_open_pages_for_people_not_raw_data(path, page):
    assert ui.source_page(path) == page


def test_every_source_a_tool_can_give_has_a_page_or_a_pdf():
    code = (ROOT / "src" / "twin_tools.py").read_text(encoding="utf-8")
    paths = set(re.findall(r'"(/(?:compliance|alerts|work-orders|assets|quality|twin/rooms))"\)', code))
    assert len(paths) == 6 and all(ui.source_page(p) for p in paths)
