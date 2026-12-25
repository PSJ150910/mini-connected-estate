"""Module 9 tests: the rules that keep the AI honest. No AI model and no API are needed.

Run with:  uv run python -m pytest -v tests/test_ask.py
"""

import asyncio
import json
import sys
from pathlib import Path

import ollama
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import ask
import twin_tools

FAKE_API = {
    "/assets": [
        {"id": "AHU-02", "name": "Air handling unit", "asset_type": "AHU", "room_id": "B1-104", "building_id": "B1"},
        {"id": "BLR-01", "name": "Gas boiler", "asset_type": "BLR", "room_id": "B1-104", "building_id": "B1"},
        {"id": "BLR-02", "name": "Gas boiler", "asset_type": "BLR", "room_id": "B2-206", "building_id": "B2"},
    ],
    "/rooms": [
        {"id": "B1-102", "name": "Classroom 2", "building_id": "B1"},
        {"id": "B1-104", "name": "Plant Room", "building_id": "B1"},
        {"id": "B2-202", "name": "Library", "building_id": "B2"},
        {"id": "B2-206", "name": "Plant Room", "building_id": "B2"},
    ],
    "/buildings": [{"id": b, "name": b} for b in ("B1", "B2", "B3")],
    "/assets/AHU-02/work-orders": [
        {"id": "WO-2", "asset_id": "AHU-02", "room_id": None, "problem": "Fan noisy", "status": "Open",
         "priority": "P3", "raised": "2026-08-20T09:00:00Z", "completed": None, "contractor": "ABC", "cost": None},
        {"id": "WO-1", "asset_id": "AHU-02", "room_id": None, "problem": "Belt slipping", "status": "Completed",
         "priority": "P3", "raised": "2026-07-29T09:00:00Z", "completed": "2026-08-14T09:00:00Z",
         "contractor": "ABC", "cost": 50.0},
    ],
}  # fmt: skip


@pytest.fixture(autouse=True)
def fake_api(monkeypatch):
    def api(path, **params):
        if path == "/resolve":
            return [{"official_id": "AHU-02"}] if params["name"] == "AHU2 Blk A" else None
        return FAKE_API[path]

    monkeypatch.setattr(twin_tools, "api", api)


@pytest.mark.parametrize(
    ("typed", "official"),
    [("AHU-02", "AHU-02"), ("ahu 2", "AHU-02"), ("AHU2 Blk A", "AHU-02"), ("the Library", "B2-202"),
     ("boiler in block B", "BLR-02"), ("Room 102", "B1-102"), ("Science Block", "B2")],
)  # fmt: skip
def test_messy_names_find_the_right_thing(typed, official):
    assert twin_tools.resolve(typed)[1] == official


@pytest.mark.parametrize("typed", ["AHU-99", "Boiler 7", "Swimming pool", "Classroom 9", "Block D", "boiler", "Plant Room"])
def test_unknown_or_unclear_names_are_never_guessed(typed):
    _, found, error = twin_tools.resolve(typed)
    assert found is None and error["found"] is False


def test_repair_history_uses_the_last_completed_job_not_the_newest():
    answer = twin_tools.repair_history("AHU-02")
    assert answer["last_completed_job"]["completed"] == "14 August 2026"
    assert [j["job"] for j in answer["unfinished_jobs"]] == ["WO-2"]


def test_invented_ids_and_dates_are_noticed():
    facts = "AHU-02 was repaired in WO-26263 on 14 August 2026"
    assert ask.unproven("AHU-02, job WO-26263, 14 August 2026", facts) == []
    assert ask.unproven("AHU-02, job WO-99999, 15 August 2026", facts) == ["15 August 2026", "WO-99999"]


CHECKS = {
    "found": True,
    "checks": [
        "B3 Fire risk assessment: OVERDUE, was due 10 October 2025",
        "B1 Fire risk assessment: OVERDUE, was due 1 November 2026, last certificate 1 November 2025",
        "BLR-01 Gas safety check: OVERDUE, was due 1 October 2026",
        "BLR-03 Gas safety check: OVERDUE, was due 22 July 2026",
    ],
}


@pytest.mark.parametrize(
    ("answer", "wrong"),
    [
        ("- B3 Fire risk assessment (due 1 November 2026)", [("B3", "1 November 2026")]),  # the real mistake
        ("- B3 Fire risk assessment (due 10 October 2025)", []),
        ("BLR-03 was due 1 October 2026 and BLR-01 22 July 2026.",
         [("BLR-03", "1 October 2026"), ("BLR-01", "22 July 2026")]),
        ("BLR-03 and BLR-01 were due 22 July 2026 and 1 October 2026.", []),
        ("B1 was due 1 November 2026, last checked on 1 November 2025.", []),
        ("BLR-01 is overdue as of 25 December 2026.", []),  # today
    ],
)  # fmt: skip
def test_a_date_of_another_asset_is_noticed(answer, wrong):
    assert ask.mixed_up(answer, ask.fact_groups(CHECKS), {"25 December 2026"}) == wrong


def test_a_job_does_not_get_the_date_of_another_job():
    groups = ask.fact_groups(twin_tools.repair_history("AHU-02"))
    assert ask.mixed_up("AHU-02 was last repaired on 14 August 2026 in job WO-1.", groups) == []
    assert ask.mixed_up("WO-2 was done on 14 August 2026.", groups) == [("WO-2", "14 August 2026")]


def fake_model(monkeypatch, *replies):
    """Replace the AI by a list of prepared replies."""
    waiting = list(replies)

    def chat(**_):
        return ollama.ChatResponse(message=ollama.Message(role="assistant", **waiting.pop(0)))

    monkeypatch.setattr(ollama, "chat", chat)


def call(tool, **arguments):
    return {"tool_calls": [{"function": {"name": tool, "arguments": arguments}}]}


def test_the_loop_runs_the_tool_and_adds_the_sources(monkeypatch):
    fake_model(monkeypatch, call("repair_history", name="AHU-02"), {"content": "On 14 August 2026."})
    result = ask.ask("When was AHU-02 last serviced?")
    assert result["answer"] == "On 14 August 2026."
    assert any("WO-1" in s["label"] for s in result["sources"])
    assert result["unproven"] == []


@pytest.mark.parametrize(
    ("second_try", "warning"),
    [("B3 was due 10 October 2025.", []), ("B3 was due 1 November 2026!", ["B3 with 1 November 2026"])],
)
def test_a_mixed_up_date_is_corrected_or_gets_a_warning(monkeypatch, second_try, warning):
    monkeypatch.setitem(ask.BY_NAME, "data_quality", lambda: CHECKS | {"sources": []})
    fake_model(monkeypatch, call("data_quality"), {"content": "B3 was due 1 November 2026."}, {"content": second_try})
    result = ask.ask("Which are overdue?")
    assert result["answer"] == second_try and result["mixed"] == warning


def test_a_confused_model_gets_an_error_message_and_not_a_crash(monkeypatch):
    fake_model(monkeypatch, call("delete_everything"), call("repair_history", wrong="x"), {"content": "Sorry."})
    result = ask.ask("Hello")
    assert [s["result"]["found"] for s in result["steps"]] == [False, False]
    assert result["sources"] == []


@pytest.mark.parametrize(("kind", "count"), [("BLR", 2), ("blr", 2), ("BLR boiler", 2), ("banana", None)])
def test_sloppy_choices_are_repaired_or_refused(kind, count):
    assert ask.run_tool("list_equipment", {"kind": kind}, None).get("count") == count


def test_the_model_is_told_the_allowed_words():
    card = next(c for c in ask.MENU if c.function.name == "safety_certificates")
    assert "GAS" in card.function.parameters.properties["check"].enum


def test_other_ai_programs_see_the_same_8_tools():
    from mcp import Client

    from mcp_server import mcp

    async def talk():
        async with Client(mcp) as client:
            tools = (await client.list_tools()).tools
            answer = await client.call_tool("repair_history", {"name": "AHU-02"})
            return tools, json.loads(answer.content[0].text)

    tools, answer = asyncio.run(talk())
    assert len(tools) == 8 and all(t.annotations.read_only_hint for t in tools)
    assert answer["last_completed_job"]["job"] == "WO-1"
