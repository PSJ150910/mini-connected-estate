"""Module 7: the plan's "How to check it works", as ONE automatic test run.

  - the report fails on the gaps we KNOW are there (data/answer_key/handover_gaps.csv)
  - after the fixes, the same check passes
  - a model with no equipment data fails clearly
  - plus: the IDS file obeys the official standard, an empty model fails, the API
    accepts an uploaded IFC, and all four report files are written

It works on THROWAWAY COPIES of the models, so data/raw/ifc/ is never changed.

Run with:  uv run python src/check_module7.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(
    ROOT
)  # our code uses paths like data/reference/..., relative to the project folder
sys.path.insert(0, str(ROOT / "src"))

import ifcopenshell
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element
import pandas as pd
from fastapi.testclient import TestClient

import handover
import handover_report
from api import app

TMP = Path(tempfile.mkdtemp(prefix="module7_"))
HANDOVER = TMP / "campus_handover.ifc"
FIXED = TMP / "campus_fixed.ifc"
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")


def run_script(*args):
    """Run one of our scripts exactly as you would type it."""
    out = subprocess.run(
        [sys.executable, *args], check=False, capture_output=True, text=True
    )
    if out.returncode not in (0, 1):
        print(out.stdout, out.stderr)
    return out


def failing_pairs(results_table):
    fails = results_table[results_table["status"] == "fail"]
    return set(zip(fails["asset"], fails["requirement"]))


print("\n1. The requirements file itself")
doc = handover.write_ids(TMP / "check.ids")  # validate=True inside: the official XSD
check(
    "IDS file passes the buildingSMART IDS 1.0 schema",
    True,
    f"{len(doc.specifications)} specifications",
)
saved = handover.load_ids(validate=True)
check(
    "The IDS in the repo matches the CSVs",
    [s.identifier for s in saved.specifications]
    == [s.identifier for s in doc.specifications],
)

print("\n2. The contractor's handover model fails on the gaps we planted")
run_script("src/make_handover_model.py", str(HANDOVER))
_, res, specs = handover.validate(HANDOVER)
summary = handover.summarise(res, specs)
key = pd.read_csv("data/answer_key/handover_gaps.csv")
expected = set(zip(key["tag"], key["property"]))
found = failing_pairs(res)
check("Verdict is FAIL", summary["verdict"] == "FAIL")
check(
    f"Exactly the {len(expected)} known gaps fail, nothing more, nothing less",
    found == expected,
    f"missed={sorted(expected - found)} extra={sorted(found - expected)}",
)
check(
    "13 of 20 assets complete",
    summary["assets_passed"] == 13,
    f"{summary['assets_passed']}/20",
)
reasons = res.set_index(["asset", "requirement"])["reason"]
check(
    "Text in a number field is explained",
    "Wrong kind" in reasons[("AHU-03", "ServiceIntervalMonths")],
)
check(
    "Bad date format is explained",
    "13/05/2019" in reasons[("CAL-02", "InstallationDate")],
)

print(
    "\n3. Fix the gaps (as you will in Bonsai + the contractor's corrections) and check again"
)
run_script("src/apply_corrections.py", str(HANDOVER), str(FIXED))
out = run_script(
    "src/handover_report.py", str(FIXED), "--out", str(TMP / "fixed_report"), "--strict"
)
check(
    "Same check now PASSES (--strict exit code 0)",
    out.returncode == 0,
    out.stdout.strip().splitlines()[0],
)
_, res_fixed, specs_fixed = handover.validate(FIXED)
s = handover.summarise(res_fixed, specs_fixed)
check(
    "20 of 20 assets, 9 of 9 types, every single check",
    s["checks_passed"] == s["checks_total"],
    f"{s['checks_passed']}/{s['checks_total']}",
)
again = run_script("src/apply_corrections.py", str(FIXED), str(TMP / "fixed_twice.ifc"))
check(
    "Running the corrections twice changes nothing",
    "0 corrections applied" in again.stdout,
)

print("\n4. Break it again: one deleted value is caught")
model = ifcopenshell.open(str(FIXED))
boiler = next(e for e in model.by_type("IfcBoiler") if e.Name == "BLR-01")
pset = ifcopenshell.util.element.get_psets(boiler)["Pset_ManufacturerOccurrence"]
ifcopenshell.api.pset.edit_pset(
    model, pset=model.by_id(pset["id"]), properties={"SerialNumber": None}
)
_, res_broken, _ = handover.validate(model)
check(
    "Only BLR-01 SerialNumber fails",
    failing_pairs(res_broken) == {("BLR-01", "SerialNumber")},
)

print("\n5. A model with no equipment data fails clearly")
_, res_bare, specs_bare = handover.validate("data/raw/ifc/campus.ifc")
bare = handover.summarise(res_bare, specs_bare)
check(
    "Verdict FAIL, 0 of 20 assets complete",
    bare["verdict"] == "FAIL" and bare["assets_passed"] == 0,
)
check(
    "Every equipment type fails, rooms still pass",
    set(specs_bare.loc[specs_bare["status"] == "pass", "spec_id"]) == {"SPACE"},
)

empty = ifcopenshell.open("data/raw/ifc/campus.ifc")
for element in list(empty.by_type("IfcDistributionElement")) + list(
    empty.by_type("IfcTransportElement")
):
    ifcopenshell.api.root.remove_product(empty, product=element)
_, res_empty, specs_empty = handover.validate(empty)
gone = handover.summarise(res_empty, specs_empty)
check(
    "A model with NO equipment at all fails, naming all 8 missing types",
    gone["verdict"] == "FAIL" and len(gone["missing_asset_types"]) == 8,
    ", ".join(gone["missing_asset_types"][:3]) + " ...",
)

print("\n6. The reports")
_, _, _, folder = handover_report.run(HANDOVER, TMP / "report")
files = {p.name for p in folder.iterdir()}
check(
    "HTML, PDF, ifctester HTML, BCF and CSV written",
    {
        "handover_report.html",
        "handover_report.pdf",
        "ifctester_report.html",
        "handover_issues.bcf",
        "handover_results.csv",
    }
    <= files,
)
check("PDF is a real PDF", (folder / "handover_report.pdf").read_bytes()[:4] == b"%PDF")
with zipfile.ZipFile(folder / "handover_issues.bcf") as bcf:
    topics = [n for n in bcf.namelist() if n.endswith("markup.bcf")]
check(
    "BCF file holds one issue per failing check",
    len(topics) == 13,
    f"{len(topics)} issues",
)

print("\n7. The API: POST /handover/validate")
api = TestClient(app)
with open(HANDOVER, "rb") as f:
    r = api.post("/handover/validate", files={"file": ("campus_handover.ifc", f)})
body = r.json()
check(
    "Upload the handover model -> FAIL with 13 failures",
    r.status_code == 200 and body["verdict"] == "FAIL" and len(body["failures"]) == 13,
)
with open(FIXED, "rb") as f:
    r = api.post(
        "/handover/validate?report=html", files={"file": ("campus_fixed.ifc", f)}
    )
check(
    "Upload the fixed model -> HTML report says PASS",
    r.status_code == 200 and ">PASS<" in r.text,
)
with open(FIXED, "rb") as f:
    r = api.post(
        "/handover/validate?report=pdf", files={"file": ("campus_fixed.ifc", f)}
    )
check(
    "PDF report comes back",
    r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF",
)
r = api.post("/handover/validate", files={"file": ("notes.txt", b"hello")})
check("A non-IFC file is refused with 400", r.status_code == 400)
r = api.post("/handover/validate", files={"file": ("broken.ifc", b"this is not IFC")})
check("A broken IFC file is refused with 400", r.status_code == 400)
r = api.get("/handover/requirements")
check(
    "GET /handover/requirements downloads the IDS",
    r.status_code == 200 and b"<ids" in r.content,
)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
