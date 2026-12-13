"""Unit tests for Module 7: the BIM-to-FM handover check.

Each test builds a TINY model in memory (one boiler, one room) so we know exactly
what is in it, then checks that the IDS rules catch what they should.

Run with:  uv run python -m pytest tests/test_handover.py -v
"""

import os
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.unit
import pytest

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
import handover
import handover_report

IDS = handover.build_ids()

GOOD_BOILER = {
    "Pset_ManufacturerTypeInformation": {
        "Manufacturer": "Ideal Heating",
        "ModelLabel": "Evomax 2 150",
    },
    "Pset_ManufacturerOccurrence": {"SerialNumber": "EVX-1"},
    "GA_AssetMaintenance": {
        "InstallationDate": "2019-08-01",
        "ServiceIntervalMonths": 12,
        "OMManual": "manual.pdf",
    },
}


def tiny_model(boiler_data=GOOD_BOILER, tag="BLR-01"):
    """A model with one boiler and nothing else. boiler_data: {pset: {property: value}}."""
    model = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcProject", name="Test"
    )
    ifcopenshell.api.unit.assign_unit(model)
    boiler = ifcopenshell.api.root.create_entity(
        model, ifc_class="IfcBoiler", name="BLR-01"
    )
    boiler.Tag = tag
    for pset_name, props in boiler_data.items():
        pset = ifcopenshell.api.pset.add_pset(model, product=boiler, name=pset_name)
        typed = {}
        for prop, value in props.items():
            if prop == "InstallationDate":
                value = model.create_entity("IfcDate", value)
            typed[prop] = value
        ifcopenshell.api.pset.edit_pset(model, pset=pset, properties=typed)
    assert project
    return model


def boiler_fails(model):
    """The (requirement -> reason) failures for the boiler only."""
    _, results, specs = handover.validate(model, handover.build_ids())
    rows = results[(results["spec_id"] == "BLR") & (results["status"] == "fail")]
    return dict(zip(rows["requirement"], rows["reason"])), specs


# ---------------------------------------------------------------
# The requirements -> IDS translation
# ---------------------------------------------------------------
def test_one_specification_per_asset_type_plus_rooms():
    assert [s.identifier for s in IDS.specifications] == [
        "AHU",
        "BLR",
        "CAL",
        "DB",
        "FAP",
        "MTR",
        "PV",
        "LIFT",
        "SPACE",
    ]


def test_plant_with_moving_parts_also_needs_a_manual():
    by_id = {s.identifier: s for s in IDS.specifications}
    assert len(by_id["BLR"].requirements) == 7  # 6 common + OMManual
    assert len(by_id["DB"].requirements) == 6  # no manual needed


def test_every_specification_requires_at_least_one_object():
    assert all(int(s.minOccurs) == 1 for s in IDS.specifications)


def test_parse_rule():
    assert handover.parse_rule(None, "IFCLABEL") is None
    assert handover.parse_rule("pattern=B[1-3]", None).options == {"pattern": "B[1-3]"}
    bounds = handover.parse_rule("min=1;max=60", "IFCINTEGER")
    assert bounds.options == {"minInclusive": 1, "maxInclusive": 60}
    assert bounds.base == "integer"


def test_plain_reason():
    assert (
        handover.plain_reason("The property set does not contain the required property")
        == "Missing"
    )
    assert (
        handover.plain_reason('The property value "0" does not match the requirements')
        == "Value not allowed: '0'"
    )
    assert "IfcLabel" in handover.plain_reason(
        'The property\'s data type "IfcLabel" does not match the required data type of "IFCINTEGER"'
    )


# ---------------------------------------------------------------
# The rules catch what they should
# ---------------------------------------------------------------
def test_complete_boiler_passes():
    fails, specs = boiler_fails(tiny_model())
    assert fails == {}
    assert specs.set_index("spec_id").loc["BLR", "status"] == "pass"


def test_missing_serial_number_fails():
    data = {**GOOD_BOILER, "Pset_ManufacturerOccurrence": {}}
    fails, _ = boiler_fails(tiny_model(data))
    assert fails == {"SerialNumber": "Missing"}


@pytest.mark.parametrize("interval", [0, 61])
def test_service_interval_out_of_range_fails(interval):
    data = {
        **GOOD_BOILER,
        "GA_AssetMaintenance": {
            **GOOD_BOILER["GA_AssetMaintenance"],
            "ServiceIntervalMonths": interval,
        },
    }
    fails, _ = boiler_fails(tiny_model(data))
    assert list(fails) == ["ServiceIntervalMonths"]


def test_interval_typed_as_text_fails():
    data = {
        **GOOD_BOILER,
        "GA_AssetMaintenance": {
            **GOOD_BOILER["GA_AssetMaintenance"],
            "ServiceIntervalMonths": "12 months",
        },
    }
    fails, _ = boiler_fails(tiny_model(data))
    assert "Wrong kind of value" in fails["ServiceIntervalMonths"]


def test_uk_style_date_fails():
    data = {
        **GOOD_BOILER,
        "GA_AssetMaintenance": {
            **GOOD_BOILER["GA_AssetMaintenance"],
            "InstallationDate": "01/08/2019",
        },
    }
    fails, _ = boiler_fails(tiny_model(data))
    assert list(fails) == ["InstallationDate"]


def test_manual_must_be_a_pdf():
    data = {
        **GOOD_BOILER,
        "GA_AssetMaintenance": {
            **GOOD_BOILER["GA_AssetMaintenance"],
            "OMManual": "see binder",
        },
    }
    fails, _ = boiler_fails(tiny_model(data))
    assert list(fails) == ["OMManual"]


def test_nickname_tag_fails():
    fails, _ = boiler_fails(tiny_model(tag="Boiler 1"))
    assert list(fails) == ["Tag"]


def test_missing_asset_types_make_the_handover_fail():
    _, results, specs = handover.validate(tiny_model(), handover.build_ids())
    summary = handover.summarise(results, specs)
    assert summary["verdict"] == "FAIL"  # only a boiler: no AHUs, no rooms ...
    assert "Air handling units" in summary["missing_asset_types"]
    assert "Boilers" not in summary["missing_asset_types"]


def test_report_works_on_an_empty_model(tmp_path):
    model = ifcopenshell.api.project.create_file(version="IFC4")
    ifcopenshell.api.root.create_entity(model, ifc_class="IfcProject", name="Empty")
    path = tmp_path / "empty.ifc"
    model.write(str(path))
    summary, _, _, folder = handover_report.run(path, tmp_path / "out")
    assert summary["verdict"] == "FAIL"
    assert len(summary["missing_asset_types"]) == 9
    assert (folder / "handover_report.pdf").exists()
