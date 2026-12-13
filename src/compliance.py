"""THE COMPLIANCE REGISTER: the brain of Module 6.

Three questions, for every asset and building the law cares about:
  1. WHAT must be checked, and how often?   -> compliance types (data/reference)
  2. WHICH certificate proves it was done?  -> certificates read from the PDFs
  3. IS IT STILL VALID today?               -> status: in date / due soon / overdue / missing

Nothing here changes the database: it only reads and calculates.
The status depends on TODAY, so it is calculated fresh every time you ask,
never stored (a stored "in date" would silently become a lie tomorrow).
"""

import os
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///data/twin.db")
ROOT = Path(__file__).resolve().parent.parent  # the project folder
TYPES_FILE = ROOT / "data" / "reference" / "compliance_types.csv"
# The two folders below can be swapped for test copies (check_module6.py does this)
DOCS_FOLDER = Path(os.environ.get("TWIN_DOCS_FOLDER", ROOT / "data" / "raw" / "docs"))
MANUAL_FOLDER = Path(os.environ.get("TWIN_MANUAL_FOLDER", ROOT / "data" / "manual"))

DUE_SOON_DAYS = 30  # "due within 30 days" = book the contractor now
PRINTED_DATE_TOLERANCE_DAYS = 7  # printed due date may differ a little from the rule

# Worst first. The matrix shows the WORST status in each cell:
# one missing fire panel certificate makes the whole building red for fire alarms.
STATUS_ORDER = ["missing", "overdue", "due_soon", "in_date"]
STATUS_LABEL = {
    "missing": "Missing",
    "overdue": "Overdue",
    "due_soon": "Due soon",
    "in_date": "In date",
}


# ---------------------------------------------------------------
# 1. SMALL BUILDING BLOCKS (easy to unit test)
# ---------------------------------------------------------------
def load_types(path=TYPES_FILE):
    """The table of compliance types: what, applies to what, how often, which law."""
    types = pd.read_csv(path, dtype=str)
    types["frequency_months"] = types["frequency_months"].astype(int)
    return types


def add_months(start, months):
    """Same day N calendar months later: 31 Aug + 6 months = 28 Feb (the month end)."""
    return (pd.Timestamp(start) + pd.DateOffset(months=months)).normalize()


def status_of(due, as_of, soon_days=DUE_SOON_DAYS):
    """The status logic from the plan, in four lines.
    Due exactly today still counts as in date (it can be done today)."""
    if due is None or pd.isna(due):
        return "missing"
    days_left = (pd.Timestamp(due).normalize() - pd.Timestamp(as_of).normalize()).days
    if days_left < 0:
        return "overdue"
    if days_left <= soon_days:
        return "due_soon"
    return "in_date"


def classify(doc_title, types):
    """Which compliance type is this document? Match its title against each pattern.
    'GAS SAFETY CERTIFICATE' -> 'GAS'. Manuals match nothing -> None."""
    title = doc_title.lower()
    for row in types.itertuples():
        if any(word in title for word in row.document_pattern.split("|")):
            return row.code
    return None


def effective_due(issued, printed, months):
    """When is the next check REALLY due? The earlier of:
    - what the contractor printed on the certificate, and
    - inspection date + the legal frequency.
    Taking the earlier one is the safe choice. A note explains any big difference."""
    by_rule = add_months(issued, months)
    note = ""
    if printed is not None and not pd.isna(printed):
        printed = pd.Timestamp(printed).normalize()
        gap = (printed - by_rule).days
        if gap > PRINTED_DATE_TOLERANCE_DAYS:
            note = f"certificate allows {gap} days longer than the law: using {by_rule:%d %b %Y}"
        elif gap < -PRINTED_DATE_TOLERANCE_DAYS:
            note = f"contractor asked for an earlier check ({printed:%d %b %Y})"
        return min(printed, by_rule), by_rule, note
    return by_rule, by_rule, "no due date printed: using the legal frequency"


def choose_current(certificates):
    """Several certificates for the same check on the same asset? The newest one counts.
    Returns the table with 'state' and 'superseded_by' filled in.
    Withdrawn certificates are ignored (they never count, but they stay on record)."""
    certs = certificates.copy()
    live = certs["state"] != "withdrawn"
    certs.loc[live, "state"] = "superseded"
    certs.loc[live, "superseded_by"] = None
    newest = (
        certs[live]
        .sort_values(["issued", "id"])
        .groupby(["compliance_type", "entity_id"])
        .tail(1)
    )
    certs.loc[newest.index, "state"] = "current"
    winner = newest.set_index(["compliance_type", "entity_id"])["id"]
    old = live & (certs["state"] == "superseded")
    certs.loc[old, "superseded_by"] = [
        winner[(t, e)]
        for t, e in zip(certs.loc[old, "compliance_type"], certs.loc[old, "entity_id"])
    ]
    return certs


# ---------------------------------------------------------------
# 2. WHAT IS REQUIRED: one row per (check, asset or building)
# ---------------------------------------------------------------
def requirements(assets, buildings, types):
    """'Every boiler needs a gas safety check', applied to OUR boilers.
    The answer is the list of things that must have a valid certificate."""
    rows = []
    for t in types.itertuples():
        if t.applies_to == "building":
            for b in buildings.itertuples():
                rows.append((t.code, b.id, "building", b.name, b.id))
        else:
            for a in assets[assets["asset_type"] == t.applies_to].itertuples():
                rows.append((t.code, a.id, "asset", a.name, a.building_id))
    return pd.DataFrame(
        rows,
        columns=[
            "compliance_type",
            "entity_id",
            "entity_kind",
            "entity_name",
            "building_id",
        ],
    )


# ---------------------------------------------------------------
# 3. THE REGISTER: requirements + current certificates + status
# ---------------------------------------------------------------
def read_tables(engine=None):
    engine = engine or create_engine(DATABASE_URL)
    with engine.connect() as conn:

        def sql(query):
            return pd.read_sql(text(query), conn)

        return {
            "types": sql("SELECT * FROM compliancetype ORDER BY code"),
            "assets": sql("SELECT id, name, asset_type, building_id FROM asset"),
            "buildings": sql("SELECT id, name FROM building ORDER BY id"),
            "certificates": sql("SELECT * FROM certificate"),
        }


def build_register(tables, as_of=None, soon_days=DUE_SOON_DAYS):
    """One row per requirement, with its current certificate and status."""
    as_of = pd.Timestamp(as_of or date.today()).normalize()
    types = tables["types"]
    need = requirements(tables["assets"], tables["buildings"], types)

    certs = tables["certificates"].copy()
    for column in ["issued", "expires_printed", "expires_by_rule"]:
        # dates only: drop any time zone the database adds (PostgreSQL does, SQLite doesn't)
        moment = pd.to_datetime(certs[column], format="mixed", utc=True)
        certs[column] = moment.dt.tz_localize(None).dt.normalize()
    history = (
        certs[certs["state"] != "withdrawn"]
        .groupby(["compliance_type", "entity_id"])
        .size()
    )
    current = certs[certs["state"] == "current"]

    register = need.merge(
        current[["compliance_type", "entity_id", "id", "issued", "expires_printed",
                 "expires_by_rule", "result", "issuer", "warnings"]],
        on=["compliance_type", "entity_id"],
        how="left",
    ).rename(columns={"id": "certificate"})  # fmt: skip

    months = register["compliance_type"].map(
        types.set_index("code")["frequency_months"]
    )
    dues, notes = [], []
    for issued, printed, m, warn in zip(
        register["issued"], register["expires_printed"], months, register["warnings"]
    ):
        if pd.isna(issued):
            dues.append(pd.NaT)
            notes.append("no certificate on file")
            continue
        due, _, note = effective_due(issued, printed, m)
        dues.append(due)
        notes.append("; ".join(n for n in [note, warn] if isinstance(n, str) and n))
    register["due"] = dues
    register["status"] = [status_of(d, as_of, soon_days) for d in register["due"]]
    register["days_left"] = [
        None if pd.isna(d) else int((d - as_of).days) for d in register["due"]
    ]
    register["note"] = notes
    register["certificates_on_file"] = [
        int(history.get((t, e), 0))
        for t, e in zip(register["compliance_type"], register["entity_id"])
    ]
    register["type_name"] = register["compliance_type"].map(
        types.set_index("code")["name"]
    )
    register["as_of"] = as_of
    order = {s: i for i, s in enumerate(STATUS_ORDER)}
    register["rank"] = register["status"].map(order)
    return (
        register.sort_values(["rank", "due", "building_id", "compliance_type"])
        .drop(columns="rank")
        .reset_index(drop=True)
    )


def expiring(register, days=30):
    """Certificates that run out in the next N days (not the ones already overdue)."""
    soon = register[register["days_left"].notna()]
    soon = soon[(soon["days_left"] >= 0) & (soon["days_left"] <= days)]
    return soon.sort_values("days_left")


# ---------------------------------------------------------------
# 4. THE ESTATE-WIDE MATRIX: building x compliance type
# ---------------------------------------------------------------
def matrix(register, types, buildings):
    """Each cell = the WORST status of that check in that building, or 'n/a'
    when the building has nothing that needs it (Block B has no calorifier)."""
    worst = (
        register.assign(
            rank=register["status"].map({s: i for i, s in enumerate(STATUS_ORDER)})
        )
        .groupby(["building_id", "compliance_type"])["rank"]
        .min()
        .map(dict(enumerate(STATUS_ORDER)))
        .unstack()
    )
    worst = worst.astype(object).fillna(
        "n/a"
    )  # NaN = nothing in that building needs it
    worst = worst.reindex(
        index=buildings["id"], columns=types["code"], fill_value="n/a"
    )
    return worst


def building_scores(register):
    """Compliance % per building = share of required items that are in date (or due soon)."""
    ok = register["status"].isin(["in_date", "due_soon"])
    score = ok.groupby(register["building_id"]).mean().mul(100).round(0)
    counts = register.groupby(["building_id", "status"]).size().unstack(fill_value=0)
    counts = counts.reindex(columns=STATUS_ORDER, fill_value=0)
    counts["required"] = counts.sum(axis=1)
    counts["compliance_%"] = score
    return counts
