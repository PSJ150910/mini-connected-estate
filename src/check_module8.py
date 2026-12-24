"""Module 8: the plan's "How to check it works", as ONE automatic test run.

  - every page of the dashboard opens without an error
  - a clicked room shows exactly the numbers the API returns for that room
  - a new alert appears on the alerts page
  - plus: every room and asset in the 3D model exists in the database under the same ID,
    live readings win over recorded ones, and old live readings are never shown as "now"

It works on a THROWAWAY COPY of data/twin.db and starts its own API, so nothing of yours changes.

Run with:  uv run python src/check_module8.py
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "dashboard")]

TMP = Path(tempfile.mkdtemp(prefix="module8_"))
with socket.socket() as s:  # ask the computer for a free port
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
DATABASE_URL = f"sqlite:///{TMP / 'twin.db'}"
os.environ["DATABASE_URL"], os.environ["API_URL"] = DATABASE_URL, f"http://127.0.0.1:{PORT}"

import httpx
import ifcopenshell
from sqlmodel import Session, create_engine, delete, select
from streamlit.testing.v1 import AppTest

from models import Alert, Asset, LiveReading, Room, Sensor

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")


def open_page(name, live=False, **state):
    """Open one dashboard page without a browser, as if the sidebar had been filled in."""
    page = AppTest.from_file(str(ROOT / "dashboard" / "views" / f"{name}.py"), default_timeout=60)
    page.session_state["time_mode"] = "Live" if live else "Recorded"
    page.session_state["replay_day"] = date(2026, 3, 18)
    page.session_state["replay_time"] = clock(11, 0)
    for key, value in state.items():
        page.session_state[key] = value
    return page.run()


def metrics(page):
    return {m.label: m.value for m in page.metric}


def main(api, engine):
    at = "2026-03-18T11:00:00+00:00"

    print("1. Does every page open?")
    for name in ["estate", "building", "room", "repairs", "alerts", "quality", "compliance", "handover"]:
        page = open_page(name)
        problems = [e.value for e in page.exception]
        check(name, not problems and page.title, problems[:1] or "")

    print("\n2. Same ID in the 3D model and the database?")
    model = ifcopenshell.open("data/raw/ifc/campus.ifc")
    with Session(engine) as session:
        rooms = {r.id for r in session.exec(select(Room))}
        assets = {a.id for a in session.exec(select(Asset))}
    check("Rooms", {s.Name for s in model.by_type("IfcSpace")} == rooms, f"{len(rooms)} rooms")
    in_model = {e.Name for e in model.by_type("IfcElement") if not e.is_a("IfcSlab")}
    check("Equipment", in_model == assets, f"{len(assets)} assets")

    print("\n3. Does a clicked room show what the API says?")
    answer = {r["id"]: r for r in api.get("/twin/rooms", params={"at": at}).json()["rooms"]}
    wrong = []
    for room_id, room in answer.items():
        if room["has_sensors"]:
            page = open_page("estate", selected={"id": room_id, "kind": "room"})
            if metrics(page).get("Temperature") != f"{room['temperature']:.1f} °C":
                wrong.append(room_id)
    check("Temperature, all rooms with sensors", not wrong, wrong or "15 rooms")
    raw = api.get(
        "/rooms/B2-202/readings", params={"start": at, "end": "2026-03-18T11:01:00+00:00"}
    ).json()
    check("Same as the raw reading", raw[0]["value"] == answer["B2-202"]["temperature"], raw[0]["value"])
    check("Hottest room is the Library", metrics(open_page("estate"))["Hottest room"] == "Library")

    print("\n4. Live data")
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.exec(delete(LiveReading))
        sensor = session.exec(
            select(Sensor).where(Sensor.room_id == "B1-102", Sensor.measure == "ZoneTemp")
        ).one()
        session.add(LiveReading(sensor_id=sensor.id, received_at=now, timestamp=now, value=31.5))
        session.commit()
        live = api.get("/twin/rooms").json()
        value = next(r for r in live["rooms"] if r["id"] == "B1-102")["temperature"]
        check("A live reading is used straight away", live["source"] == "live" and value == 31.5, f"{value} °C")
        check("Live page shows it", metrics(open_page("estate", live=True))["Hottest room"] == "Classroom 2")
        session.exec(delete(LiveReading))
        old = now - timedelta(minutes=5)
        session.add(LiveReading(sensor_id=sensor.id, received_at=old, timestamp=old, value=31.5))
        session.commit()
    check("A 5 minute old reading is not called live", api.get("/twin/rooms").json()["source"] == "recorded")

    print("\n5. Does a new alert appear?")
    page = open_page("alerts")
    before = len(page.main.button)
    with Session(engine) as session:
        alert = Alert(
            rule="SILENT", source="live", severity="high", building_id="B3", started=now,
            raised_at=now, readings=1, message="Check 8: test alert",
        )  # fmt: skip
        session.add(alert)
        session.commit()
        alert_id = alert.id
    page.run()  # what the page does by itself every 3 seconds
    check("It is on the page after the next refresh", any("test alert" in m.value for m in page.markdown))
    check("It has its own buttons", len(page.main.button) == before + 2)
    api.post(f"/alerts/{alert_id}/close", params={"note": "test"}).raise_for_status()
    page.run()
    check("It goes away when it is closed", not any("test alert" in m.value for m in page.markdown))

    print("\n6. Handover page")
    page = open_page("handover", selected={"id": "BLR-02", "kind": "asset"})
    check("Shows the verdict", "FAIL" in page.error[0].value if page.error else page.success)
    gaps = [m.value for m in page.markdown if m.value.startswith("❌")]
    check("Clicking BLR-02 lists what is missing", len(gaps) == 2, gaps)


if __name__ == "__main__":
    if not Path("data/twin.db").exists():
        sys.exit("No database yet. Make it with:  uv run python src/rebuild.py")
    shutil.copy("data/twin.db", TMP / "twin.db")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api:app", "--app-dir", "src", "--port", str(PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url=os.environ["API_URL"], timeout=30) as api:
            for _ in range(60):  # wait until the API is awake
                try:
                    api.get("/buildings")
                    break
                except httpx.TransportError:
                    time.sleep(0.5)
            main(api, create_engine(DATABASE_URL))
    finally:
        server.terminate()
        server.wait()
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{sum(results)} of {len(results)} checks passed.")
    sys.exit(0 if all(results) else 1)
