"""Apply the contractor's corrections to the handover model (the "fix and resubmit" step).

Some gaps you fix by hand in Bonsai. Others need facts only the contractor has, such as
a serial number from a data plate. They send those back as a small CSV.
Running this twice is safe: it only changes values that are still different.

Run with:  uv run python src/apply_corrections.py                       (fixes campus_handover.ifc in place)
           uv run python src/apply_corrections.py IN.ifc OUT.ifc
Reads:     data/raw/handover/contractor_corrections.csv
"""

import sys

import ifcopenshell
import ifcopenshell.util.element
import pandas as pd

from make_handover_model import WHERE_IT_GOES, set_value

SOURCE = sys.argv[1] if len(sys.argv) > 1 else "data/raw/ifc/campus_handover.ifc"
TARGET = sys.argv[2] if len(sys.argv) > 2 else SOURCE


def main():
    model = ifcopenshell.open(SOURCE)
    elements = list(model.by_type("IfcDistributionElement")) + list(
        model.by_type("IfcTransportElement")
    )
    by_name = {e.Name: e for e in elements}
    fixes = pd.read_csv("data/raw/handover/contractor_corrections.csv", dtype=str)

    changed = 0
    for fix in fixes.itertuples():
        element = by_name[fix.tag]
        if fix.field == "tag_in_model":
            old = element.Tag
            if old == fix.new_value:
                continue  # already right (maybe you fixed it in Bonsai)
            element.Tag = fix.new_value
        else:
            pset_name, prop = WHERE_IT_GOES[fix.field]
            old = ifcopenshell.util.element.get_pset(element, pset_name, prop)
            stored_as_text = (
                isinstance(old, str) and fix.field == "service_interval_months"
            )
            if str(old) == fix.new_value and not stored_as_text:
                continue
            set_value(model, element, fix.field, fix.new_value)
        changed += 1
        print(
            f"  {fix.tag:8} {fix.field:24} {old!r} -> {fix.new_value!r}   ({fix.source})"
        )
    model.write(TARGET)
    print(
        f"Saved {TARGET}: {changed} corrections applied ({len(fixes) - changed} were already right)."
    )


if __name__ == "__main__":
    main()
