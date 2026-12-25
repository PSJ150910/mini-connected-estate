"""Module 10 tests: the chat without AI understands different words, and never guesses.

Run with:  uv run python -m pytest -v tests/test_quick_answers.py
"""

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import quick_answers
import same_meaning
import twin_tools

AT = datetime(2026, 3, 18, 11, 0, tzinfo=UTC)
ROOMS = {
    "B1-102": ("Classroom 2", 23.4, 1160, 30), "B1-103": ("Main Hall", 23.3, 1069, 82),
    "B1-104": ("Plant Room", None, None, None), "B1-107": ("IT Suite", 23.1, 1083, 22),
    "B2-201": ("Science Lab", None, None, None), "B2-203": ("Prep Room", None, None, None),
    "B3-301": ("Staff Room", None, None, None), "B3-302": ("Reception", None, None, None),
    "B3-303": ("Head Office", None, None, None),
    "B2-202": ("Library", 27.9, 1058, 26), "B2-206": ("Plant Room", None, None, None),
    "B3-304": ("Canteen", 21.5, 439, 0),
}  # fmt: skip
ASSETS = {"AHU-02": "B1-104", "BLR-01": "B1-104", "BLR-02": "B2-206", "FAP-02": "B2-202", "LIFT-01": "B1-103"}


@pytest.fixture(autouse=True)
def asked(monkeypatch):
    """A pretend API. Returns the list of questions that it got."""
    log = []

    def api(path, **params):
        log.append((path, params))
        if path == "/rooms":
            return [{"id": i, "name": r[0], "building_id": i[:2]} for i, r in ROOMS.items()]
        if path == "/assets":
            return [{"id": i, "name": i, "asset_type": i.split("-")[0], "room_id": r, "building_id": r[:2]}
                    for i, r in ASSETS.items()]  # fmt: skip
        if path == "/twin/rooms":
            rooms = [{"id": i, "name": r[0], "temperature": r[1], "co2": r[2], "people": r[3], "timestamp": params["at"],
                      "has_sensors": r[1] is not None} for i, r in ROOMS.items()]  # fmt: skip
            return {"source": "recorded", "rooms": rooms}
        raise AssertionError(f"not expected: {path}")

    monkeypatch.setattr(twin_tools, "api", api)
    return log


def understand(text):
    q = quick_answers.Question(text, AT)
    assert not q.unknown, q.unknown
    return q


@pytest.mark.parametrize(
    ("text", "topic", "thing"),
    [
        ("How warm is the cafeteria?", "rooms", "B3-304"),
        ("temprature of the libary", "rooms", "B2-202"),
        ("temp of the computer lab", "rooms", "B1-107"),
        ("how full is the assembly hall", "rooms", "B1-103"),
        ("When was the elevator last maintained?", "repairs", "LIFT-01"),
        ("pending works orders for boiler 2", "repairs", "BLR-02"),
        ("Is any repair still open on AHU2 Blk A?", "repairs", "AHU-02"),
        ("is anything open on the lift", "repairs", "LIFT-01"),
        ("is the lift working", "problems", "LIFT-01"),
        ("how come the library is overheated", "why", "B2-202"),
        ("is the fire alarm certificate up to date in block b", "certificates", "FAP-02"),
        ("is the lift safe to use", "certificates", "LIFT-01"),
        ("who made the boiler in block b", "documents", "BLR-02"),
        ("where is AHU-02", "equipment", "AHU-02"),
    ],
)
def test_different_words_same_meaning(text, topic, thing):
    q = understand(text)
    assert (q.topic, (q.equipment() or q.rooms)) == (topic, [thing])


@pytest.mark.parametrize(
    "text", ["How warm is the swimming pool?", "How long is the warranty on AHU-02?", "What is the capital of France?",
             "which rooms are not empty", "average temperature of the library", "humidity in the library"]
)  # fmt: skip
def test_an_unknown_word_gives_no_answer(text):
    result = quick_answers.answer(text, at=AT)
    assert not result["understood"] and not result["steps"] and "Sorry" in result["answer"]


@pytest.mark.parametrize("text", ["When was AHU-99 last serviced?", "problems in block D", "how warm is classroom 9"])
def test_a_thing_that_does_not_exist_is_not_found(text):
    result = quick_answers.answer(text, at=AT)
    assert "was not found" in result["answer"] and not result["steps"]


def test_it_refuses_to_change_something():
    assert "I can't do that" in quick_answers.answer("Please close alert 1 for me.")["answer"]
    assert "I can't do that" not in quick_answers.answer("order the rooms by temperature", at=AT)["answer"]


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        ("show me all sensor readings in professional way", "Library", "Canteen"),
        ("which rooms are coldest first, list temperature below 23.35", "Canteen", "Main Hall"),
        ("rooms with co2 above 1060 ppm", "Classroom 2", "Main Hall"),
        ("rooms between 23.1 and 23.4 degrees", "Classroom 2", "IT Suite"),
    ],
)
def test_room_tables(text, first, last):
    q = quick_answers.Question(text, AT)
    q.words -= {"coldest"}
    rows = [line for line in quick_answers.about_rooms(q)[0].splitlines() if line.startswith("|")][2:]
    assert rows[0].startswith(f"|{first}") and rows[-1].startswith(f"|{last}")


@pytest.mark.parametrize(
    ("text", "moment"),
    [
        ("library temperature on 5 June 2026 at 2 pm", "2026-06-05T14:00"),
        ("library temperature 05/06/2026", "2026-06-05T11:00"),
        ("library temperature June 5th 09:30", "2026-06-05T09:30"),
        ("library temperature 2026-06-05T10:15", "2026-06-05T10:15"),
        ("library temperature yesterday", "2026-03-17T11:00"),
        ("library temperature", "2026-03-18T11:00"),
    ],
)
def test_dates_in_the_question(asked, text, moment):
    quick_answers.answer(text, at=AT)
    assert next(p["at"] for path, p in asked if path == "/twin/rooms").startswith(moment)


def test_a_wrong_date_is_not_guessed():
    assert not quick_answers.answer("library temperature on 31 June 2026", at=AT)["understood"]


def test_a_follow_up_question_keeps_the_topic():
    history = [{"role": "user", "content": "how warm is the library"}, {"role": "assistant", "content": "27.9"}]
    assert "Canteen" in quick_answers.answer("and the canteen?", history, AT)["answer"]


def test_the_public_website_asks_each_thing_once(monkeypatch):
    calls = []
    monkeypatch.undo()  # the real api(), with a pretend server behind it
    monkeypatch.setattr(twin_tools, "ask_api", lambda path, **params: calls.append(path) or [path])
    monkeypatch.setattr(twin_tools, "_memory", {})
    monkeypatch.setattr(twin_tools, "nothing_changes", True)
    for _ in range(2):
        twin_tools.api("/assets").append("changed by accident")
        twin_tools.api("/twin/rooms", at="2026-03-18T11:00")
        twin_tools.api("/twin/rooms", at=None)  # "now" must always be asked again
    assert calls == ["/assets", "/twin/rooms", "/twin/rooms", "/twin/rooms"]
    assert twin_tools.api("/assets") == ["/assets"]
    monkeypatch.setattr(twin_tools, "nothing_changes", False)
    twin_tools.api("/alerts")
    twin_tools.api("/alerts")
    assert calls[-2:] == ["/alerts", "/alerts"]


def test_every_word_in_the_list_is_understood():
    """A new line in same_meaning.py must lead to a word that the program knows."""
    for other, ours in same_meaning.WORDS.items():
        text = f"{other} 5" if ours in ("above", "below") else other
        q = quick_answers.Question(text, AT)
        assert not q.unknown, f"{other}: {q.unknown}"
