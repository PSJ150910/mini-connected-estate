"""Step 2: turn the plain-English requirements into an IDS file a computer can check.

Run with:  uv run python src/make_ids.py
Reads:     data/reference/handover_requirements.csv  (WHAT data is needed)
           data/reference/handover_asset_types.csv   (WHICH objects need it)
Creates:   data/reference/handover_requirements.ids  (buildingSMART IDS 1.0, an XML file)
"""

from handover import IDS_PATH, write_ids

doc = write_ids()
print(f"Saved {IDS_PATH} and it passed the official IDS 1.0 XML schema check.")
for spec in doc.specifications:
    print(f"  {spec.identifier:5} {spec.name:24} {len(spec.requirements)} requirements")
