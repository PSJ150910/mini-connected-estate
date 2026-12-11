"""LOAD THE COMPLIANCE REGISTER into the database (a step of rebuild.py).

Run with:  uv run python src/load_compliance.py     (rebuild.py runs it for you)

  1. compliance types   <- data/reference/compliance_types.csv
  2. certificates       <- facts read out of every PDF in data/raw/docs
  3. each certificate   -> its asset or building, using the ONE ID links from Module 2
  4. people's decisions <- data/manual/certificate_decisions.csv (added / withdrawn)
  5. newest certificate per check = 'current', older ones = 'superseded'

Every certificate is inserted while app_user says "rebuild.py", so the audit log
shows where each one came from.
"""

import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificate_store import (
    insert,
    make_row,
    read_decisions,
    refresh_states,
    signed_in,
    where_is,
)
from compliance import DATABASE_URL, DOCS_FOLDER, load_types
from extract_certificates import extract

engine = create_engine(DATABASE_URL)
types = load_types()
months = types.set_index("code")["frequency_months"]
applies_to = types.set_index("code")["applies_to"]

with engine.begin() as conn:
    if conn.execute(text("SELECT COUNT(*) FROM certificate")).scalar():
        raise SystemExit(
            "Certificates are already loaded. Use certificate_admin.py to add or withdraw one,\n"
            "or rebuild.py to start again from the raw files."
        )
    # 1. Compliance types (reference data: replaced, not audited)
    conn.execute(text("DELETE FROM compliancetype"))
    types.to_sql("compliancetype", conn, if_exists="append", index=False)

    # 3. Links: which asset or building each PDF is about (from Module 2's matching)
    links = pd.read_sql(text("SELECT document_id, entity_id FROM documentlink"), conn)
    linked = links.groupby("document_id")["entity_id"].apply(list).to_dict()
    decisions = read_decisions()
    added = (
        decisions[decisions["action"] == "added"]
        .set_index("file")["entity_id"]
        .to_dict()
    )
    withdrawn = set(decisions.loc[decisions["action"] == "withdrawn", "file"])

    loaded, problems = 0, []
    with signed_in(conn, "rebuild.py", "Loaded from data/raw/docs (Module 6)"):
        for path in sorted(DOCS_FOLDER.glob("*.pdf")):
            facts = extract(path, types)
            if facts["compliance_type"] is None:
                continue  # a manual, not a certificate
            entities = (
                [added[path.name]] if path.name in added else linked.get(path.name, [])
            )
            if len(entities) != 1:
                problems.append(
                    f"{path.name}: linked to {entities or 'nothing'}, skipped"
                )
                continue
            place = where_is(conn, entities[0])
            if place is None:
                problems.append(f"{path.name}: {entities[0]} does not exist, skipped")
                continue
            kind, building = place
            code = facts["compliance_type"]
            if kind == "asset":
                asset_type = conn.execute(
                    text("SELECT asset_type FROM asset WHERE id = :i"),
                    {"i": entities[0]},
                ).scalar()
                right = asset_type == applies_to[code]
            else:
                right = applies_to[code] == "building"
            if not right:
                facts["warnings"] = "; ".join(
                    filter(
                        None,
                        [
                            facts["warnings"],
                            f"a {code} certificate does not fit {entities[0]}",
                        ],
                    )
                )
            if path.name in withdrawn:
                facts["state"] = "withdrawn"
            insert(
                conn, make_row(facts, entities[0], kind, building, int(months[code]))
            )
            loaded += 1
        refresh_states(conn)

    states = dict(
        conn.execute(
            text("SELECT state, COUNT(*) FROM certificate GROUP BY state")
        ).all()
    )

print(f"Compliance types: {len(types)}")
print(f"Certificates: {loaded} loaded  {states}")
for problem in problems:
    print(f"  PROBLEM: {problem}")
