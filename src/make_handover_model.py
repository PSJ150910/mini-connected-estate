"""Pretend to be the contractor: hand over a BIM model WITH equipment data (and some gaps).

Our Module 1 model (campus.ifc) has the geometry and the tags, but no maintenance data.
At the end of a real project, the contractor fills that in from their data sheet.
We copy their sheet, mistakes and all, into the model.

Run with:  uv run python src/make_handover_model.py
Reads:     data/raw/ifc/campus.ifc, data/raw/handover/contractor_asset_data.csv
Creates:   data/raw/ifc/campus_handover.ifc
"""

import sys

import ifcopenshell
import ifcopenshell.api.pset
import pandas as pd

SOURCE = "data/raw/ifc/campus.ifc"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "data/raw/ifc/campus_handover.ifc"

# Contractor sheet column  ->  (property set, property name)
WHERE_IT_GOES = {
    "manufacturer": ("Pset_ManufacturerTypeInformation", "Manufacturer"),
    "model": ("Pset_ManufacturerTypeInformation", "ModelLabel"),
    "serial_number": ("Pset_ManufacturerOccurrence", "SerialNumber"),
    "installation_date": ("GA_AssetMaintenance", "InstallationDate"),
    "service_interval_months": ("GA_AssetMaintenance", "ServiceIntervalMonths"),
    "om_manual": ("GA_AssetMaintenance", "OMManual"),
}


def ifc_value(model, column, text):
    """Store each value with the IFC type a real authoring tool would use."""
    if column == "installation_date":
        return model.create_entity(
            "IfcDate", text
        )  # a date field, even if typed wrongly
    if column == "service_interval_months" and text.isdigit():
        return model.create_entity("IfcInteger", int(text))
    if column == "serial_number":
        return model.create_entity("IfcIdentifier", text)
    return model.create_entity("IfcLabel", text)  # free text, e.g. "12 months"


def set_value(model, element, column, text):
    """Write one value into the right property set (creating the set if needed)."""
    pset_name, prop = WHERE_IT_GOES[column]
    psets = {
        rel.RelatingPropertyDefinition.Name: rel.RelatingPropertyDefinition
        for rel in element.IsDefinedBy
        if rel.is_a("IfcRelDefinesByProperties")
    }
    pset = psets.get(pset_name) or ifcopenshell.api.pset.add_pset(
        model, product=element, name=pset_name
    )
    ifcopenshell.api.pset.edit_pset(
        model, pset=pset, properties={prop: ifc_value(model, column, text)}
    )


def main():
    model = ifcopenshell.open(SOURCE)
    by_name = {e.Name: e for e in model.by_type("IfcDistributionElement")}
    by_name |= {e.Name: e for e in model.by_type("IfcTransportElement")}
    sheet = pd.read_csv(
        "data/raw/handover/contractor_asset_data.csv", dtype=str
    ).fillna("")

    filled = 0
    for row in sheet.itertuples():
        element = by_name[row.tag]
        element.Tag = row.tag_in_model  # what the contractor typed in the Tag box
        for column in WHERE_IT_GOES:
            text = getattr(row, column).strip()
            if text:  # a blank cell means the contractor never filled it in
                set_value(model, element, column, text)
                filled += 1
    model.write(TARGET)
    print(f"Saved {TARGET}: {filled} values filled in for {len(sheet)} assets.")


if __name__ == "__main__":
    main()
