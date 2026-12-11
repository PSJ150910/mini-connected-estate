"""SAVING CERTIFICATES: the only code that writes to the certificate table.

Used by load_compliance.py (rebuild) and certificate_admin.py (a person adding or
withdrawing one). Every write happens with a NAME and a REASON in app_user, so the
audit triggers from Module 3 record who did it and why.

Golden thread rules kept here:
  - a certificate row is never deleted; old ones become 'superseded'
  - a wrong one is 'withdrawn', with a reason, and stays on record
  - the PDF's fingerprint is stored, so a swapped file can be detected
"""

import csv
from contextlib import contextmanager
from datetime import UTC, datetime

import pandas as pd
from sqlalchemy import text

from compliance import MANUAL_FOLDER, add_months, choose_current

DECISIONS_FILE = MANUAL_FOLDER / "certificate_decisions.csv"
DECISION_COLUMNS = ["decided_at", "file", "action", "entity_id", "decided_by", "reason"]
COLUMNS = [
    "id", "compliance_type", "entity_id", "entity_kind", "building_id", "cert_no",
    "issuer", "engineer", "result", "area_text", "issued", "expires_printed",
    "expires_by_rule", "state", "superseded_by", "file_sha256", "warnings",
]  # fmt: skip


@contextmanager
def signed_in(conn, user, reason):
    """Write the name and reason where the audit triggers look, then wipe it again."""
    conn.execute(
        text("UPDATE app_user SET name = :name, reason = :reason WHERE id = 1"),
        {"name": user, "reason": reason},
    )
    try:
        yield
    finally:
        conn.execute(
            text("UPDATE app_user SET name = 'unknown', reason = NULL WHERE id = 1")
        )


def where_is(conn, entity_id):
    """('asset' or 'building', building it is in) for an ID, or None if it doesn't exist."""
    asset = conn.execute(
        text("SELECT building_id FROM asset WHERE id = :i"), {"i": entity_id}
    ).first()
    if asset:
        return "asset", asset[0]
    building = conn.execute(
        text("SELECT id FROM building WHERE id = :i"), {"i": entity_id}
    ).first()
    return ("building", building[0]) if building else None


def make_row(facts, entity_id, entity_kind, building_id, months):
    """One certificate row, ready for the database."""

    def as_text(moment):
        return (
            None
            if moment is None or pd.isna(moment)
            else pd.Timestamp(moment).isoformat(sep=" ")
        )

    return {
        "id": facts["id"],
        "compliance_type": facts["compliance_type"],
        "entity_id": entity_id,
        "entity_kind": entity_kind,
        "building_id": building_id,
        "cert_no": facts["cert_no"],
        "issuer": facts["issuer"],
        "engineer": facts["engineer"],
        "result": facts["result"],
        "area_text": facts["area_text"],
        "issued": as_text(facts["issued"]),
        "expires_printed": as_text(facts["expires_printed"]),
        "expires_by_rule": as_text(add_months(facts["issued"], months)),
        "state": facts.get("state", "current"),
        "superseded_by": None,
        "file_sha256": facts["file_sha256"],
        "warnings": facts["warnings"],
    }


def insert(conn, row):
    names = ", ".join(COLUMNS)
    params = ", ".join(f":{c}" for c in COLUMNS)
    conn.execute(text(f"INSERT INTO certificate ({names}) VALUES ({params})"), row)


def refresh_states(conn):
    """After any change: work out again which certificate is current for each check.
    Only rows whose state really changes are updated (so the audit log stays clean)."""
    certs = pd.read_sql(
        text(
            "SELECT id, compliance_type, entity_id, issued, state, superseded_by FROM certificate"
        ),
        conn,
    )
    if certs.empty:
        return []
    before = certs.set_index("id")[["state", "superseded_by"]].copy()
    after = choose_current(certs).set_index("id")[["state", "superseded_by"]]
    changed = []
    for cert_id in after.index:
        old, new = before.loc[cert_id], after.loc[cert_id]
        old_by = None if pd.isna(old["superseded_by"]) else old["superseded_by"]
        new_by = None if pd.isna(new["superseded_by"]) else new["superseded_by"]
        if old["state"] != new["state"] or old_by != new_by:
            conn.execute(
                text(
                    "UPDATE certificate SET state = :s, superseded_by = :b WHERE id = :i"
                ),
                {"s": new["state"], "b": new_by, "i": cert_id},
            )
            changed.append((cert_id, old["state"], new["state"]))
    return changed


def read_decisions():
    """The decisions file: certificates people added or withdrew (kept in Git)."""
    if not DECISIONS_FILE.exists():
        return pd.DataFrame(columns=DECISION_COLUMNS)
    return pd.read_csv(DECISIONS_FILE, dtype=str).fillna("")


def record_decision(file, action, entity_id, user, reason):
    """Append one line to the decisions file, so rebuild.py repeats the decision."""
    new_file = not DECISIONS_FILE.exists()
    DECISIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with DECISIONS_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(DECISION_COLUMNS)
        writer.writerow(
            [
                datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
                file,
                action,
                entity_id,
                user,
                reason,
            ]
        )
