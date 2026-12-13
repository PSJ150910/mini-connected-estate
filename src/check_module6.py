"""Module 6: the plan's "How to check it works", as ONE automatic test run.

  - every expired certificate created in Module 1 shows as overdue
  - removing a certificate turns its cell red
  - the expiring-soon list matches what we count by hand
  - plus: extraction, links, audit trail, fingerprints, renewals, rebuild replay

It works on THROWAWAY COPIES of the database, the PDFs and the decision files,
so your real data/twin.db and data/manual/ are never changed.

Run with:  uv run python src/check_module6.py      (after rebuild.py)
"""

import ast
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="module6_"))
shutil.copy(ROOT / "data" / "twin.db", TMP / "twin.db")
shutil.copytree(ROOT / "data" / "raw" / "docs", TMP / "docs")
shutil.copytree(ROOT / "data" / "manual", TMP / "manual")
ENV = {
    **os.environ,
    "DATABASE_URL": f"sqlite:///{TMP / 'twin.db'}",
    "TWIN_DOCS_FOLDER": str(TMP / "docs"),
    "TWIN_MANUAL_FOLDER": str(TMP / "manual"),
}
os.environ.update(ENV)  # set BEFORE importing our code, so it uses the copies

sys.path.insert(0, str(ROOT / "src"))
import pandas as pd
from fastapi.testclient import TestClient

import compliance
from api import app
from extract_certificates import extract
from make_sample_certificate import make_certificate

api = TestClient(app)
db = sqlite3.connect(TMP / "twin.db")
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")


def register(as_of):
    return compliance.build_register(compliance.read_tables(), as_of)


def run(*args):
    out = subprocess.run(
        [sys.executable, str(ROOT / "src" / args[0]), *args[1:]],
        check=False,  # we look at the result ourselves
        cwd=ROOT,
        env=ENV,
        capture_output=True,
        text=True,
    )
    if out.returncode != 0:
        print(out.stdout, out.stderr)
    return out


# The "answer key": Module 1's own table of documents, read straight from its source code
tree = ast.parse((ROOT / "src" / "make_documents.py").read_text(encoding="utf-8"))
table = next(
    n.value
    for n in ast.walk(tree)
    if isinstance(n, ast.Assign) and n.targets[0].id == "DOCUMENTS"
)
truth = pd.DataFrame(
    ast.literal_eval(ast.unparse(table).replace("date(", "(")),
    columns=["file", "doc_type", "area", "tag", "inspected", "months"],
)
truth["inspected"] = [pd.Timestamp(date(*d)) for d in truth["inspected"]]
truth = truth[truth["months"] > 0]  # certificates only, not manuals
MODULE1_TODAY = pd.Timestamp("2026-11-23")  # the 'today' make_documents.py used
truth["due_module1"] = [
    i + timedelta(days=round(m * 30.44))
    for i, m in zip(truth["inspected"], truth["months"])
]
truth["code"] = [
    compliance.classify(t, compliance.load_types()) for t in truth["doc_type"]
]
truth["key"] = list(
    zip(truth["code"], truth["tag"])
)  # (check, asset): B1 has two checks
expired_in_module1 = set(truth.loc[truth["due_module1"] < MODULE1_TODAY, "key"])

print("1. Extraction and links")
types = compliance.load_types()
read = {f: extract(TMP / "docs" / f, types) for f in truth["file"]}
same_dates = all(read[r.file]["issued"] == r.inspected for r in truth.itertuples())
check(
    "All 18 certificates read, dates equal Module 1's",
    same_dates and len(read) == 18,
    f"{len(read)} read",
)
certs = pd.read_sql("SELECT * FROM certificate", db)
links = dict(zip(certs["id"], certs["entity_id"]))
check(
    "Each certificate linked to the right asset or building",
    all(links.get(r.file) == r.tag for r in truth.itertuples()),
)

print("2. Every expired certificate from Module 1 shows as overdue")


def overdue_keys(reg):
    late = reg[reg["status"] == "overdue"]
    return set(zip(late["compliance_type"], late["entity_id"]))


reg = register(MODULE1_TODAY)
check(
    f"The {len(expired_in_module1)} expired on 23 Nov 2026 are all overdue",
    len(expired_in_module1) == 9 and expired_in_module1 == overdue_keys(reg),
    ", ".join(f"{t} {e}" for t, e in sorted(expired_in_module1)),
)
today = register(date.today())
truth["due_today"] = [
    min(i + pd.DateOffset(months=m), d)
    for i, m, d in zip(truth["inspected"], truth["months"], truth["due_module1"])
]
expected_today = set(truth.loc[truth["due_today"] < pd.Timestamp(date.today()), "key"])
check(
    f"Today ({date.today():%d %b %Y}) the overdue list matches the answer key",
    expected_today == overdue_keys(today),
    f"{len(expected_today)} overdue",
)
missing = today[today["status"] == "missing"]
check(
    "Emergency lighting flagged MISSING in all 3 buildings",
    sorted(missing["entity_id"]) == ["B1", "B2", "B3"]
    and set(missing["compliance_type"]) == {"EMERG-LIGHT"},
)

print("3. Expiring-soon list matches the hand count")
# Counted by hand from the PDFs:
#  on 23 Nov 2026, next 30 days: FAP-01 (fire alarm, due 2 Dec)
#  on 11 Dec 2026, next 90 days: B1 asbestos (3 Feb 2027), FAP-03 (8 Mar 2027; printed 10 Mar,
#                                but 6 calendar months from 8 Sep is 8 Mar, the earlier date wins)
soon = compliance.expiring(reg, 30)
check("23 Nov, 30 days: only FAP-01", list(soon["entity_id"]) == ["FAP-01"])
soon = compliance.expiring(register("2026-12-11"), 90)
check(
    "11 Dec, 90 days: B1 asbestos, FAP-03", list(soon["entity_id"]) == ["B1", "FAP-03"]
)
answer = api.get(
    "/compliance/expiring", params={"days": 90, "as_of": "2026-12-11"}
).json()
check(
    "/compliance/expiring?days=90 gives the same list",
    [i["entity_id"] for i in answer["items"]] == ["B1", "FAP-03"],
)

print("4. Removing a certificate turns its cell red")
cell = api.get("/compliance/matrix").json()["matrix"]["B2"]["FRA"]
out = run(
    "certificate_admin.py", "withdraw", "Fire Risk Assessment - Science.pdf",
    "--user", "check_module6", "--reason", "Test: certificate removed",
)  # fmt: skip
after = api.get("/compliance/matrix").json()["matrix"]["B2"]["FRA"]
check(
    "Science block fire risk assessment: in_date -> missing",
    cell == "in_date" and after == "missing",
    f"{cell} -> {after}",
)
logged = db.execute(
    "SELECT changed_by, reason FROM audit_log WHERE table_name='certificate' "
    "AND record_id='Fire Risk Assessment - Science.pdf' AND action='UPDATE'"
).fetchall()
check(
    "The withdrawal is in the audit log, with name and reason",
    ("check_module6", "Test: certificate removed") in logged,
)

print("5. A renewed certificate replaces the old one (and is logged)")
before = api.get(
    "/compliance", params={"check": "FIRE-ALARM", "building": "B1"}
).json()["items"][0]["status"]
pdf = make_certificate(
    TMP / "inbox" / "FireAlarm_TeachingBlock_Dec2026.pdf",
    "Fire Alarm Service Certificate", "Fire Alarm Control Panel, Teaching Block",
    pd.Timestamp(date.today()) - pd.Timedelta(days=2), 6,
)  # fmt: skip
out = run(
    "certificate_admin.py", "add", str(pdf), "--entity", "FAP-01",
    "--user", "check_module6", "--reason", "Test: fire alarm serviced",
)  # fmt: skip
now = api.get("/compliance", params={"check": "FIRE-ALARM", "building": "B1"}).json()[
    "items"
][0]
check(
    "FAP-01: overdue -> in_date",
    before == "overdue" and now["status"] == "in_date",
    f"{before} -> {now['status']}",
)
old = db.execute(
    "SELECT state, superseded_by FROM certificate WHERE id='FireAlarm_Cert_TeachingBlock.pdf'"
).fetchone()
check("Old certificate kept as 'superseded'", old == ("superseded", pdf.name), str(old))
history = api.get("/compliance/history/FAP-01").json()
actions = [(a["record_id"], a["action"], a["changed_by"]) for a in history["audit_log"]]
check(
    "History shows both certificates and 3 audit entries",
    len(history["certificates"]) == 2
    and (pdf.name, "INSERT", "check_module6") in actions
    and ("FireAlarm_Cert_TeachingBlock.pdf", "UPDATE", "check_module6") in actions,
    f"{len(actions)} entries",
)

print("6. Golden thread: traceable and tamper-evident")
certs = pd.read_sql("SELECT id, file_sha256 FROM certificate", db)
inserted = {
    r[0]
    for r in db.execute(
        "SELECT record_id FROM audit_log WHERE table_name='certificate' AND action='INSERT'"
    )
}
check(
    "Every certificate has an INSERT in the audit log",
    set(certs["id"]) <= inserted,
    f"{len(certs)} certificates",
)
same = all(
    hashlib.sha256((TMP / "docs" / r.id).read_bytes()).hexdigest() == r.file_sha256
    for r in certs.itertuples()
)
check("Every PDF still matches its stored fingerprint", same)
blocked = False
try:
    db.execute("DELETE FROM audit_log WHERE table_name='certificate'")
except sqlite3.DatabaseError:
    blocked = True
check("Nobody can delete the certificate history from the audit log", blocked)

print("7. Rebuild repeats people's decisions")
db.execute("DELETE FROM certificate")  # throwaway copy: start the certificates again
db.commit()
out = run("load_compliance.py")
states = dict(db.execute("SELECT id, state FROM certificate").fetchall())
check(
    "After reloading: renewal current, old one superseded, FRA withdrawn",
    states.get(pdf.name) == "current"
    and states.get("FireAlarm_Cert_TeachingBlock.pdf") == "superseded"
    and states.get("Fire Risk Assessment - Science.pdf") == "withdrawn",
)

db.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(results)} of {len(results)} checks pass")
sys.exit(0 if all(results) else 1)
