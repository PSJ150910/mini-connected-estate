"""Module 5: the plan's "How to check it works", as ONE automatic test run.

  1. Both hidden faults from Module 1 are flagged (history).
  2. When we inject a new fault into the live stream, an alert appears within a minute.
  3. The context endpoint shows the right repair history and manual.

Needs Mosquitto:  docker compose up -d mqtt
Run with:         uv run python src/check_module5.py
"""

import socket
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, func, select

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from api import app
from baselines import DATABASE_URL
from models import Alert

engine = create_engine(DATABASE_URL)
api = TestClient(app)
results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")


def run(script, *args, background=False):
    command = [sys.executable, "-u", str(ROOT / "src" / script), *args]
    if background:
        return subprocess.Popen(
            command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
        )
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)


def find(**filters):
    with Session(engine) as session:
        query = select(Alert)
        for field, value in filters.items():
            query = query.where(getattr(Alert, field) == value)
        return session.exec(query.order_by(Alert.id.desc())).first()


print("1. History: are both hidden faults flagged?")
run("detect_history.py")
library = find(source="history", rule="TEMP-HIGH", room_id="B2-202")
check(
    "FAULT-1 Library heating valve (9-29 March)",
    library is not None and library.started.month == 3,
    library.message if library else "",
)
co2 = find(source="history", rule="FLATLINE", sensor_id="BLKB_GF_SCI_LAB_CO2")
check(
    "FAULT-2 Science Lab CO2 sensor frozen",
    co2 is not None,
    co2.message[:70] if co2 else "",
)

print("\n2. Live: does an injected fault raise an alert within a minute?")
try:
    socket.create_connection(("localhost", 1883), timeout=2).close()
except OSError:
    sys.exit("  Mosquitto is not running. Start it with:  docker compose up -d mqtt")
with Session(engine) as session:
    last_id = session.exec(select(func.max(Alert.id))).one() or 0
subscriber = run("live_subscriber.py", background=True)
time.sleep(4)
publisher = run(
    "live_publisher.py", "--start", "2026-06-02 16:00", "--every", "1", background=True
)
try:
    time.sleep(12)  # let normal evening data flow first
    injected = time.time()
    run("inject_fault.py", "ahu-left-on")
    alert = None
    while time.time() - injected < 60 and alert is None:
        time.sleep(0.5)
        new = find(source="live", rule="ENERGY-HIGH", building_id="B1")
        alert = new if new and new.id > last_id else None
    seconds = time.time() - injected
    check(
        "Injected 'AHU-01 fan stuck on' -> ENERGY-HIGH alert",
        alert is not None,
        f"after {seconds:.0f} s" if alert else "no alert in 60 s",
    )
    frozen = find(source="live", rule="FLATLINE", sensor_id="BLKB_GF_SCI_LAB_CO2")
    check(
        "Frozen CO2 sensor also caught live", frozen is not None and frozen.id > last_id
    )

    print("\n3. Context: right repair history and manual?")
    if alert:
        time.sleep(3)  # let a few more readings arrive
        context = api.get(f"/alerts/{alert.id}/context").json()
        top = context["suspects"][0]["asset_id"] if context["suspects"] else None
        check("Top suspect is AHU-01", top == "AHU-01", f"(got {top})")
        manuals = [m["file"] for m in context["manuals"]]
        check(
            "Manual O&M_AHU_1_2.pdf attached",
            "O&M_AHU_1_2.pdf" in manuals,
            str(manuals),
        )
        jobs = [j for j in context["work_orders"] if j["asset_id"] == "AHU-01"]
        check("AHU-01 repair history attached", len(jobs) > 0, f"{len(jobs)} jobs")
        check(
            "Cost and carbon estimated",
            (context["cost"]["extra_cost_gbp"] or 0) > 0,
            f"£{context['cost']['extra_cost_gbp']}, {context['cost']['extra_co2_kg']} kg CO2e",
        )
    library_context = api.get(f"/alerts/{library.id}/context").json()
    same = [j["id"] for j in library_context["work_orders"] if j["same_symptom"]]
    check("Library alert links the 'Too hot' complaints", len(same) == 3, str(same))
    check(
        "Library alert links AHU3_manual.pdf",
        any(m["file"] == "AHU3_manual.pdf" for m in library_context["manuals"]),
    )
finally:
    run("inject_fault.py", "clear")
    publisher.terminate()
    subscriber.terminate()

print(f"\n{sum(results)} of {len(results)} checks passed.")
sys.exit(0 if all(results) else 1)
