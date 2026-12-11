"""Unit tests for Module 6: the small rules the compliance register is built on.

Run with:  uv run python -m pytest tests/test_compliance.py -v
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from compliance import (
    add_months,
    choose_current,
    classify,
    effective_due,
    expiring,
    load_types,
    matrix,
    requirements,
    status_of,
)
from extract_certificates import parse_certificate

TYPES = load_types()
TODAY = pd.Timestamp("2026-12-11")

SAMPLE = """GAS SAFETY CERTIFICATE
Issued by: Smith and Sons Ltd
Certificate No: AB-12345
Site: Greenfield Academy, 12 School Lane
Equipment / Area: Science Block Boiler
Date of inspection: 19 March 2026
Next inspection due: 19 March 2027
Result: Satisfactory
Engineer: Jane Doe
"""


# ---- status logic: in date / due soon / overdue / missing ----
@pytest.mark.parametrize(
    "due, expected",
    [
        (None, "missing"),
        ("2026-12-10", "overdue"),  # yesterday
        ("2026-12-11", "due_soon"),  # due today: still allowed today
        ("2027-01-10", "due_soon"),  # exactly 30 days
        ("2027-01-11", "in_date"),  # 31 days
    ],
)
def test_status_of(due, expected):
    assert status_of(due and pd.Timestamp(due), TODAY) == expected


def test_add_months_uses_calendar_months():
    assert add_months("2026-08-31", 6) == pd.Timestamp("2027-02-28")  # no 31 Feb
    assert add_months("2022-04-20", 60) == pd.Timestamp("2027-04-20")


def test_effective_due_takes_the_earlier_date():
    due, by_rule, note = effective_due(
        pd.Timestamp("2026-09-08"), pd.Timestamp("2027-03-10"), 6
    )
    assert (
        due == by_rule == pd.Timestamp("2027-03-08") and note == ""
    )  # 2 days: within tolerance


def test_effective_due_flags_a_too_generous_certificate():
    # contractor wrote 12 months on a 6-month check
    due, _, note = effective_due(
        pd.Timestamp("2026-06-02"), pd.Timestamp("2027-06-02"), 6
    )
    assert due == pd.Timestamp("2026-12-02") and "longer than the law" in note


def test_classify():
    assert classify("Gas Safety Certificate", TYPES) == "GAS"
    assert classify("Loler Thorough Examination Report", TYPES) == "LOLER"
    assert classify("Fire Risk Assessment", TYPES) == "FRA"
    assert classify("Fire Alarm Service Certificate", TYPES) == "FIRE-ALARM"
    assert classify("O&M Manual", TYPES) is None


# ---- extraction ----
def test_parse_certificate_reads_every_fact():
    facts = parse_certificate(SAMPLE)
    assert facts["title"] == "Gas Safety Certificate"
    assert facts["cert_no"] == "AB-12345"
    assert facts["area_text"] == "Science Block Boiler"
    assert facts["issued"] == pd.Timestamp("2026-03-19")
    assert facts["expires_printed"] == pd.Timestamp("2027-03-19")
    assert facts["warnings"] == ""


def test_parse_certificate_warns_when_facts_are_missing():
    text = SAMPLE.replace("Date of inspection: 19 March 2026\n", "").replace(
        "Greenfield Academy", "Other School"
    )
    facts = parse_certificate(text)
    assert facts["issued"] is None
    assert "no issued found" in facts["warnings"]
    assert "Other School" in facts["warnings"]


def test_parse_certificate_reads_uk_dates_day_first():
    facts = parse_certificate(SAMPLE.replace("19 March 2026", "03/04/2026"))
    assert facts["issued"] == pd.Timestamp("2026-04-03")  # 3 April, not 4 March


# ---- current vs superseded vs withdrawn ----
def test_newest_certificate_is_current():
    certs = pd.DataFrame(
        {
            "id": ["old.pdf", "new.pdf", "wrong.pdf"],
            "compliance_type": ["GAS"] * 3,
            "entity_id": ["BLR-01"] * 3,
            "issued": pd.to_datetime(["2025-10-01", "2026-10-01", "2026-12-01"]),
            "state": ["current", "current", "withdrawn"],
            "superseded_by": [None, None, None],
        }
    )
    out = choose_current(certs).set_index("id")
    assert out.loc["new.pdf", "state"] == "current"
    assert out.loc["old.pdf", "state"] == "superseded"
    assert out.loc["old.pdf", "superseded_by"] == "new.pdf"
    assert (
        out.loc["wrong.pdf", "state"] == "withdrawn"
    )  # newest, but withdrawn never counts


# ---- requirements and the matrix ----
ASSETS = pd.DataFrame(
    {
        "id": ["BLR-01", "BLR-02", "FAP-01"],
        "name": ["Boiler", "Boiler", "Fire panel"],
        "asset_type": ["BLR", "BLR", "FAP"],
        "building_id": ["B1", "B2", "B1"],
    }
)
BUILDINGS = pd.DataFrame({"id": ["B1", "B2"], "name": ["Block A", "Block B"]})


def test_requirements_apply_rules_to_our_assets():
    need = requirements(ASSETS, BUILDINGS, TYPES)
    gas = need[need["compliance_type"] == "GAS"]
    assert sorted(gas["entity_id"]) == ["BLR-01", "BLR-02"]
    fra = need[need["compliance_type"] == "FRA"]
    assert sorted(fra["entity_id"]) == ["B1", "B2"]  # building-level check
    assert need[need["compliance_type"] == "LOLER"].empty  # no lifts here


def test_matrix_shows_the_worst_status_and_na():
    register = pd.DataFrame(
        {
            "building_id": ["B1", "B1", "B2"],
            "compliance_type": ["FIRE-ALARM", "FIRE-ALARM", "GAS"],
            "status": ["in_date", "overdue", "in_date"],
        }
    )
    grid = matrix(register, TYPES, BUILDINGS)
    assert grid.loc["B1", "FIRE-ALARM"] == "overdue"  # one bad panel = red cell
    assert grid.loc["B2", "GAS"] == "in_date"
    assert grid.loc["B2", "LOLER"] == "n/a"


def test_expiring_excludes_overdue():
    register = pd.DataFrame(
        {"entity_id": ["A", "B", "C", "D"], "days_left": [-5, 0, 30, 31]}
    )
    assert list(expiring(register, 30)["entity_id"]) == ["B", "C"]
