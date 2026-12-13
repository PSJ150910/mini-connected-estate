"""ADD or WITHDRAW a certificate, the proper way: with your name and a reason.

Add a new (or renewed) certificate:
    uv run python src/certificate_admin.py add inbox/FAP-01_renewal.pdf --entity FAP-01 \\
        --user Jaswanth --reason "Fire alarm serviced, certificate from contractor"

Withdraw one that is wrong (it stays on record, it just stops counting):
    uv run python src/certificate_admin.py withdraw "scan0043.pdf" \\
        --user Jaswanth --reason "Certificate was for another site"

What happens when you add one:
  1. the facts are read out of the PDF (same code as the rebuild)
  2. checks: is it really a certificate? does the asset exist? is it the right kind?
  3. the PDF is copied into data/raw/docs (the shared drive of the twin)
  4. the row is inserted with your name -> the audit log records it
  5. the older certificate for the same check becomes 'superseded' -> also logged
  6. the decision is written in data/manual/ so rebuild.py repeats it
"""

import argparse
import csv
import shutil
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificate_store import (
    insert,
    make_row,
    record_decision,
    refresh_states,
    signed_in,
    where_is,
)
from compliance import DATABASE_URL, DOCS_FOLDER, MANUAL_FOLDER, load_types
from extract_certificates import extract


def add(engine, pdf, entity_id, user, reason):
    pdf = Path(pdf)
    if not pdf.exists():
        raise SystemExit(f"No file called {pdf}")
    target = DOCS_FOLDER / pdf.name
    if target.exists():
        raise SystemExit(f"{pdf.name} is already filed. Rename the new PDF first.")

    types = load_types()
    facts = extract(pdf, types)
    code = facts["compliance_type"]
    if code is None:
        raise SystemExit(f"'{facts['title']}' is not a compliance certificate.")
    if facts["issued"] is None:
        raise SystemExit("Could not read the inspection date: check the PDF by hand.")
    rule = types.set_index("code").loc[code]

    with engine.begin() as conn:  # all or nothing: row, supersede and log together
        place = where_is(conn, entity_id)
        if place is None:
            raise SystemExit(f"No asset or building called {entity_id}")
        kind, building = place
        if kind == "asset":
            asset_type = conn.execute(
                text("SELECT asset_type FROM asset WHERE id = :i"), {"i": entity_id}
            ).scalar()
            fits = asset_type == rule["applies_to"]
        else:
            fits = rule["applies_to"] == "building"
        if not fits:
            raise SystemExit(
                f"A {rule['name']} certificate is for a {rule['applies_to']}, not {entity_id}."
            )
        with signed_in(conn, user, reason):
            insert(
                conn,
                make_row(
                    facts, entity_id, kind, building, int(rule["frequency_months"])
                ),
            )
            changes = refresh_states(conn)
        shutil.copy2(pdf, target)  # only once the database part worked

    # Remember the decision (so rebuild.py links the new file the same way)
    record_decision(pdf.name, "added", entity_id, user, reason)
    _remember_link(pdf.name, entity_id, user, reason)
    print(
        f"Added {pdf.name}: {rule['name']} for {entity_id}, inspected {facts['issued']:%d %b %Y}"
    )
    for cert_id, old, new in changes:
        if cert_id != pdf.name:
            print(f"  {cert_id}: {old} -> {new}")
    if facts["warnings"]:
        print(f"  WARNING: {facts['warnings']}")


def withdraw(engine, cert_id, user, reason):
    with engine.begin() as conn:
        state = conn.execute(
            text("SELECT state FROM certificate WHERE id = :i"), {"i": cert_id}
        ).scalar()
        if state is None:
            raise SystemExit(f"No certificate called {cert_id}")
        if state == "withdrawn":
            raise SystemExit(f"{cert_id} is already withdrawn")
        with signed_in(conn, user, reason):
            conn.execute(
                text(
                    "UPDATE certificate SET state = 'withdrawn', superseded_by = NULL WHERE id = :i"
                ),
                {"i": cert_id},
            )
            changes = refresh_states(conn)  # an older certificate may count again
    record_decision(cert_id, "withdrawn", "", user, reason)
    print(f"Withdrew {cert_id} (kept on record, no longer counts)")
    for other, old, new in changes:
        print(f"  {other}: {old} -> {new}")


def _remember_link(file_name, entity_id, user, reason):
    """Module 2's matcher reads review_decisions.csv: a human decision beats a guess."""
    path = MANUAL_FOLDER / "review_decisions.csv"
    if not path.exists():
        path.write_text(
            "source,raw_name,matched_id,decided_by,reason\n", encoding="utf-8"
        )
    needs_newline = not path.read_text(encoding="utf-8").endswith("\n")
    with path.open("a", encoding="utf-8", newline="") as f:
        if needs_newline:
            f.write("\n")
        csv.writer(f).writerow(["docs", file_name, entity_id, user, reason])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Add or withdraw a compliance certificate"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    p_add = sub.add_parser("add", help="file a new or renewed certificate")
    p_add.add_argument("pdf")
    p_add.add_argument(
        "--entity", required=True, help="asset or building ID, e.g. FAP-01 or B2"
    )
    p_wd = sub.add_parser("withdraw", help="stop a wrong certificate from counting")
    p_wd.add_argument("certificate", help="its file name")
    for p in (p_add, p_wd):
        p.add_argument("--user", required=True, help="who is doing this")
        p.add_argument("--reason", required=True, help="why (an auditor will ask!)")
    args = parser.parse_args()

    engine = create_engine(DATABASE_URL)
    if args.action == "add":
        add(engine, args.pdf, args.entity, args.user, args.reason)
    else:
        withdraw(engine, args.certificate, args.user, args.reason)
