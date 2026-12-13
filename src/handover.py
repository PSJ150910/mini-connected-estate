"""The BIM-to-FM handover check: shared code used by the scripts, the API and the tests.

The idea in one line:
    requirements (CSV, plain English)  ->  IDS file (computer-checkable)  ->  ifctester  ->  pass/fail table

Nothing here writes files except write_ids(). The scripts decide where reports go.
"""

import re
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import ifcopenshell
import pandas as pd
from ifctester import ids

REQUIREMENTS_CSV = Path("data/reference/handover_requirements.csv")
ASSET_TYPES_CSV = Path("data/reference/handover_asset_types.csv")
IDS_PATH = Path("data/reference/handover_requirements.ids")

# Which requirement groups each kind of thing has to meet
GROUPS = {
    "maintainable": ["maintainable"],
    "needs_manual": [
        "maintainable",
        "needs_manual",
    ],  # everything above + an O&M manual
    "space": ["space"],
}


# ---------------------------------------------------------------
# 1. CSV rule text  ->  IDS "facets"
# ---------------------------------------------------------------
def parse_rule(rule, data_type):
    """Turn 'pattern=...' or 'min=1;max=60' into an ifctester Restriction (or None)."""
    if not isinstance(rule, str) or not rule.strip():
        return None
    parts = dict(part.split("=", 1) for part in rule.split(";"))
    if "pattern" in parts:
        return ids.Restriction(base="string", options={"pattern": parts["pattern"]})
    options = {}
    if "min" in parts:
        options["minInclusive"] = int(parts["min"])
    if "max" in parts:
        options["maxInclusive"] = int(parts["max"])
    base = "integer" if data_type == "IFCINTEGER" else "double"
    return ids.Restriction(base=base, options=options)


def make_facet(req):
    """One requirement row -> one IDS requirement facet (Attribute or Property)."""
    value = parse_rule(req.rule, req.data_type)
    note = f"{req.req_id}: {req.plain_english}. Why: {req.why_the_fm_team_needs_it}"
    if not isinstance(
        req.property_set, str
    ):  # no property set = a built-in IFC attribute
        return ids.Attribute(name=req.property, value=value, instructions=note)
    return ids.Property(
        propertySet=req.property_set,
        baseName=req.property,
        dataType=req.data_type,
        value=value,
        instructions=note,
    )


def build_ids(requirements=None, asset_types=None):
    """Build the whole IDS document from the two CSV files."""
    if requirements is None:
        requirements = pd.read_csv(REQUIREMENTS_CSV)
    if asset_types is None:
        asset_types = pd.read_csv(ASSET_TYPES_CSV, keep_default_na=False)

    doc = ids.Ids(
        title="Greenfield Academy: asset information requirements for handover",
        author="data.team@greenfield.example",
        version="1.0",
        date=date.today().isoformat(),
        description="What every maintainable asset and room must carry when the model is handed to FM.",
        purpose="BIM-to-FM handover acceptance test",
        milestone="Handover",
    )

    def add_spec(identifier, name, ifc_class, predefined_type, group, description):
        spec = ids.Specification(
            name=name,
            identifier=identifier,
            ifcVersion=["IFC4"],
            minOccurs=1,  # "required": the model MUST contain at least one of these
            description=description,
        )
        spec.applicability.append(
            ids.Entity(name=ifc_class, predefinedType=predefined_type or None)
        )
        wanted = requirements[requirements["applies_to"].isin(GROUPS[group])]
        for req in wanted.itertuples():
            spec.requirements.append(make_facet(req))
        doc.specifications.append(spec)

    for row in asset_types.itertuples():
        add_spec(
            row.asset_type,
            row.label,
            row.ifc_class,
            row.predefined_type,
            row.group,
            f"Every one of the {row.label.lower()} must carry the data the FM team needs.",
        )
    add_spec(
        "SPACE",
        "Rooms",
        "IFCSPACE",
        None,
        "space",
        "Every room must be identifiable and measured.",
    )
    return doc


def load_ids(path=IDS_PATH, validate=False):
    """Open an IDS file. validate=True also checks it against the official IDS 1.0 XML schema.

    ifctester 0.9.0 forgets each specification's `identifier` when it reads a file
    (it writes it fine). So we read the identifiers ourselves and put them back.
    """
    doc = ids.open(str(path), validate=validate)
    namespace = {"ids": "http://standards.buildingsmart.org/IDS"}
    xml_specs = ET.parse(path).getroot().findall(".//ids:specification", namespace)
    for spec, xml_spec in zip(doc.specifications, xml_specs):
        spec.identifier = spec.identifier or xml_spec.get("identifier")
    return doc


def write_ids(path=IDS_PATH):
    """Write the IDS file, then read it back WITH the official XML schema check."""
    build_ids().to_xml(str(path))
    return load_ids(
        path, validate=True
    )  # raises an error if the file breaks the standard


# ---------------------------------------------------------------
# 2. Run the check and flatten the answer into a table
# ---------------------------------------------------------------
def facet_name(facet):
    """Short name of a requirement: the property or attribute it is about."""
    return facet.baseName if isinstance(facet, ids.Property) else facet.name


def plain_reason(reason):
    """ifctester explains failures in technical words. Say it the way a person would."""
    if "does not contain the required property" in reason:
        return "Missing"
    if "does not match the required data type" in reason:
        found = re.search(r'data type "([^"]+)"', reason)
        return f"Wrong kind of value (stored as {found.group(1) if found else 'another type'})"
    if (
        "does not match the requirements" in reason
        or "does not match the requirement" in reason
    ):
        value = re.search(r'value "([^"]*)"', reason)
        return (
            f"Value not allowed: {value.group(1)!r}" if value else "Value not allowed"
        )
    if (
        "not exist" in reason
        or "not found" in reason
        or "was not" in reason
        or "empty" in reason
    ):
        return "Missing"
    return reason


def validate(model, id_doc=None):
    """Check an IFC model (a path or an opened file) against the IDS.

    Returns (id_doc, results, specs):
      results: one row per (asset, requirement) with pass / fail and a plain reason
      specs:   one row per specification (asset type) with its overall status
    """
    if isinstance(model, (str, Path)):
        model = ifcopenshell.open(str(model))
    if id_doc is None:
        id_doc = load_ids()
    id_doc.validate(model)

    rows, spec_rows = [], []
    for spec in id_doc.specifications:
        entities = list(spec.applicable_entities)
        spec_rows.append(
            {
                "spec_id": spec.identifier,
                "spec": spec.name,
                "found": len(entities),
                "failed": len(spec.failed_entities),
                "status": "pass" if spec.status else "fail",
                "problem": "" if entities else "None found in the model",
            }
        )
        for facet in spec.requirements:
            failed = {f["element"].id(): f["reason"] for f in facet.failures}
            for element in entities:
                reason = failed.get(element.id())
                rows.append(
                    {
                        "spec_id": spec.identifier,
                        "asset": element.Name,
                        "tag_in_model": getattr(element, "Tag", None),
                        "ifc_class": element.is_a(),
                        "global_id": element.GlobalId,
                        "requirement": facet_name(facet),
                        "req_id": (facet.instructions or "").split(":")[0],
                        "status": "fail" if reason else "pass",
                        "reason": plain_reason(reason) if reason else "",
                    }
                )
    results = pd.DataFrame(
        rows,
        columns=[
            "spec_id",
            "asset",
            "tag_in_model",
            "ifc_class",
            "global_id",
            "requirement",
            "req_id",
            "status",
            "reason",
        ],
    )
    return id_doc, results, pd.DataFrame(spec_rows)


def summarise(results, specs):
    """The one-screen answer: did the handover pass, and how badly did it fail?"""
    assets = results[results["spec_id"] != "SPACE"]
    asset_ok = assets.groupby("asset")["status"].apply(lambda s: (s == "pass").all())
    return {
        "verdict": "PASS" if (specs["status"] == "pass").all() else "FAIL",
        "specifications_passed": int((specs["status"] == "pass").sum()),
        "specifications_total": len(specs),
        "assets_passed": sum(bool(ok) for ok in asset_ok),
        "assets_total": int(asset_ok.size),
        "checks_passed": int((results["status"] == "pass").sum()),
        "checks_total": len(results),
        "missing_asset_types": specs.loc[specs["found"] == 0, "spec"].tolist(),
    }
