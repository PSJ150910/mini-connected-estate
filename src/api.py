"""The digital twin API: a "menu" of web addresses that other programs can call.

Run with:   uv run python -m uvicorn api:app --app-dir src --reload
Then open:  http://127.0.0.1:8000/docs   (FastAPI builds this page for you)

By default it reads data/twin.db (SQLite). To use PostgreSQL in Docker instead:
    $env:DATABASE_URL = "postgresql+pg8000://twin:twin_local_only@localhost:5432/twin"
"""

import json
import os
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

import ifcopenshell
from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from sqlalchemy import text
from sqlmodel import Session, create_engine, desc, func, select

import compliance
import demo_clock
import handover
import handover_report
from models import (
    Alert,
    Alias,
    Asset,
    Building,
    Document,
    DocumentLink,
    LiveReading,
    Reading,
    Room,
    Sensor,
    WorkOrder,
)
from root_cause import build_context

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///data/twin.db")
engine = create_engine(DATABASE_URL)
# Module 10: on the public website (render.yaml sets this) visitors can read everything but change nothing
PUBLIC_DEMO = os.environ.get("PUBLIC_DEMO") == "1"

app = FastAPI(
    title="Mini Connected Estate API",
    description="One ID for every asset, joining BIM, BMS, CAFM and documents.",
)


def get_session():
    """FastAPI calls this for every request: open a database session, then close it."""
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]  # "this endpoint needs a session"


def as_utc(moment):
    """Times typed without a time zone (2026-03-01) are read as UTC, like our data."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


def asset_or_404(session, asset_id):
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail=f"No asset called {asset_id}")
    return asset


# ---------------------------------------------------------------
# THE MENU: each @app.get(...) is one web address
# ---------------------------------------------------------------
@app.get("/buildings")
def list_buildings(session: SessionDep):
    """All buildings on the campus."""
    return session.exec(select(Building)).all()


@app.get("/rooms/{room_id}")
def get_room(room_id: str, session: SessionDep):
    """One room, with its assets and sensors."""
    room = session.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail=f"No room called {room_id}")
    return {
        "room": room,
        "assets": session.exec(select(Asset).where(Asset.room_id == room_id)).all(),
        "sensors": session.exec(select(Sensor).where(Sensor.room_id == room_id)).all(),
    }


@app.get("/assets/{asset_id}")
def get_asset(asset_id: str, session: SessionDep):
    """EVERYTHING about one asset, from all four systems, in one answer."""
    asset = asset_or_404(session, asset_id)
    sensors = session.exec(select(Sensor).where(Sensor.asset_id == asset_id)).all()
    latest = {}
    for sensor in sensors:  # the newest reading of each sensor
        reading = session.exec(
            select(Reading)
            .where(Reading.sensor_id == sensor.id)
            .order_by(desc(Reading.timestamp))
        ).first()
        latest[sensor.id] = reading
    return {
        "asset": asset,  # from BIM
        "latest_readings": latest,  # from BMS
        "work_orders": get_work_orders(asset_id, session),  # from CAFM
        "documents": session.exec(  # from the PDFs
            select(Document)
            .join(DocumentLink)
            .where(DocumentLink.entity_id == asset_id)
        ).all(),
        "also_known_as": [  # every messy name that means this asset
            {"source": alias.source, "name": alias.raw_name}
            for alias in session.exec(
                select(Alias).where(Alias.official_id.contains(asset_id))
            )
        ],
    }


@app.get("/assets/{asset_id}/readings")
def get_readings(
    asset_id: str,
    session: SessionDep,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 100,
):
    """Sensor readings for one asset, newest first. Optional time window."""
    asset_or_404(session, asset_id)
    query = (
        select(Reading)
        .join(Sensor)
        .where(Sensor.asset_id == asset_id)
        .order_by(desc(Reading.timestamp))
        .limit(limit)
    )
    if start:
        query = query.where(Reading.timestamp >= as_utc(start))
    if end:
        query = query.where(Reading.timestamp < as_utc(end))
    return session.exec(query).all()


@app.get("/assets/{asset_id}/work-orders")
def get_work_orders(asset_id: str, session: SessionDep):
    """Repair jobs for one asset, newest first."""
    asset_or_404(session, asset_id)
    query = (
        select(WorkOrder)
        .where(WorkOrder.asset_id == asset_id)
        .order_by(desc(WorkOrder.raised))
    )
    return session.exec(query).all()


@app.get("/resolve")
def resolve_name(name: str, session: SessionDep):
    """Type any messy name (e.g. 'AHU2 Blk A') and get the official ID back."""
    matches = session.exec(
        select(Alias).where(Alias.raw_name.ilike(name.strip()))
    ).all()
    if not matches:
        raise HTTPException(status_code=404, detail=f"Never seen the name '{name}'")
    return matches


# ---------------------------------------------------------------
# MODULE 3: data trust (quality report and audit log)
# ---------------------------------------------------------------
def rows(session, query, **params):
    """Run plain SQL and return a list of dictionaries (FastAPI turns them into JSON)."""
    result = session.connection().execute(text(query), params)
    return [dict(row._mapping) for row in result]


@app.get("/quality")
def quality_overview(session: SessionDep):
    """Data quality score (0-100) for every building, from the last quality_report.py run."""
    scores = rows(session, "SELECT * FROM quality_score ORDER BY building_id, check_id")
    buildings = {}
    for row in scores:
        buildings.setdefault(row["building_id"], []).append(row["score"])
    return {
        "checked_at": scores[0]["checked_at"] if scores else None,
        "buildings": {b: round(sum(s) / len(s), 1) for b, s in buildings.items()},
        "checks": scores,
    }


@app.get("/quality/{building_id}")
def quality_for_building(building_id: str, session: SessionDep):
    """Score, check results and every problem found for one building."""
    checks = rows(
        session, "SELECT * FROM quality_score WHERE building_id = :b", b=building_id
    )
    if not checks:
        raise HTTPException(status_code=404, detail=f"No quality report for {building_id}")
    return {
        "building_id": building_id,
        "score": round(sum(c["score"] for c in checks) / len(checks), 1),
        "checks": checks,
        "issues": rows(
            session,
            "SELECT check_id, item, detail FROM quality_issue WHERE building_id = :b",
            b=building_id,
        ),
    }


@app.get("/audit-log")
def audit_log(
    session: SessionDep,
    table: str | None = None,
    record_id: str | None = None,
    limit: int = 50,
):
    """Who changed what, when and why. Newest first. Filter by table or record."""
    query = "SELECT * FROM audit_log WHERE 1 = 1"
    if table:
        query += " AND table_name = :table"
    if record_id:
        query += " AND record_id = :record_id"
    query += " ORDER BY id DESC LIMIT :limit"
    return rows(session, query, table=table, record_id=record_id, limit=limit)


@app.get("/health")
def health(session: SessionDep):
    """Is the API awake, and can it reach its database? Docker, Render and our daily check ask this (Module 10)."""
    return {"status": "ok", "rooms": session.exec(select(func.count()).select_from(Room)).one(), "public_demo": PUBLIC_DEMO}


@app.get("/", include_in_schema=False)
def home():
    """Opening the main address sends you to the /docs page."""
    return RedirectResponse(url="/docs")
# ---------------------------------------------------------------
# MODULE 4: room readings for analysis
# ---------------------------------------------------------------
@app.get("/rooms")
def list_rooms(session: SessionDep):
    """All rooms on the campus (id, name, building)."""
    return session.exec(select(Room).order_by(Room.id)).all()


@app.get("/rooms/{room_id}/readings")
def get_room_readings(
    room_id: str,
    session: SessionDep,
    measure: str = "ZoneTemp",
    start: datetime | None = None,
    end: datetime | None = None,
):
    """Every reading of ONE measure in ONE room, oldest first.

    measure: ZoneTemp (temperature C), Occ (people), CO2 (ppm)
    """
    if session.get(Room, room_id) is None:
        raise HTTPException(status_code=404, detail=f"No room called {room_id}")
    query = (
        select(Reading.timestamp, Reading.value)
        .join(Sensor)
        .where(Sensor.room_id == room_id, Sensor.measure == measure)
        .order_by(Reading.timestamp)
    )
    if start:
        query = query.where(Reading.timestamp >= as_utc(start))
    if end:
        query = query.where(Reading.timestamp < as_utc(end))
    return [{"timestamp": t, "value": v} for t, v in session.exec(query)]

# ---------------------------------------------------------------
# MODULE 5: early warning and root cause
# ---------------------------------------------------------------
DOCS_FOLDER = Path(__file__).resolve().parent.parent / "data" / "raw" / "docs"


@app.get("/alerts")
def list_alerts(
    session: SessionDep,
    status: str | None = "open",
    rule: str | None = None,
    source: str | None = None,
    building_id: str | None = None,
    limit: int = 50,
):
    """Alerts, newest first. Filters: status=open|closed|all, rule=TEMP-HIGH, source=live|history."""
    query = select(Alert)
    if status and status != "all":
        query = query.where(Alert.status == status)
    if rule:
        query = query.where(Alert.rule == rule)
    if source:
        query = query.where(Alert.source == source)
    if building_id:
        query = query.where(Alert.building_id == building_id)
    return session.exec(query.order_by(desc(Alert.raised_at), desc(Alert.id)).limit(limit)).all()


@app.get("/alerts/summary")
def alerts_summary(session: SessionDep):
    """How many open alerts per rule, and what the open ones cost."""
    alerts = session.exec(select(Alert).where(Alert.status == "open")).all()
    by_rule = {}
    for a in alerts:
        by_rule[a.rule] = by_rule.get(a.rule, 0) + 1
    return {
        "open_alerts": len(alerts),
        "by_rule": by_rule,
        "extra_kwh": round(sum(a.extra_kwh or 0 for a in alerts), 1),
        "extra_cost_gbp": round(sum(a.extra_cost_gbp or 0 for a in alerts), 2),
        "extra_co2_kg": round(sum(a.extra_co2_kg or 0 for a in alerts), 1),
    }


def alert_or_404(session, alert_id):
    alert = session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f"No alert number {alert_id}")
    return alert


@app.get("/alerts/{alert_id}")
def get_alert(alert_id: int, session: SessionDep):
    return alert_or_404(session, alert_id)


@app.get("/alerts/{alert_id}/context")
def get_alert_context(alert_id: int, session: SessionDep):
    """ONE CLICK from alert to root cause: suspects, evidence, repair history, manuals, cost."""
    return build_context(session, alert_or_404(session, alert_id))


@app.post("/alerts/{alert_id}/close")
def close_alert(alert_id: int, session: SessionDep, note: str = ""):
    """Mark an alert as dealt with (a person decides, not the computer)."""
    if PUBLIC_DEMO:
        raise HTTPException(status_code=403, detail="This is a public demo: you can look, but not change anything.")
    alert = alert_or_404(session, alert_id)
    alert.status = "closed"
    if note:
        alert.message += f" | Closed: {note}"
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert


@app.get("/documents/{file_name}")
def open_document(file_name: str):
    """Open a manual or certificate PDF in the browser."""
    path = (DOCS_FOLDER / file_name).resolve()
    if path.parent != DOCS_FOLDER.resolve() or not path.exists():  # no "../" tricks
        raise HTTPException(status_code=404, detail=f"No document called {file_name}")
    return FileResponse(path, media_type="application/pdf")


# ---------------------------------------------------------------
# MODULE 6: compliance register (the golden thread)
# ---------------------------------------------------------------
def compliance_register(session, as_of):
    """Build the register fresh for the date asked (default: today)."""
    tables = compliance.read_tables(session.get_bind())
    return tables, compliance.build_register(tables, as_of)


def as_records(frame):
    """A pandas table -> JSON-friendly list of dicts (dates as 2026-12-02, gaps as null)."""
    return json.loads(frame.to_json(orient="records", date_format="iso", date_unit="s"))


def with_links(records):
    for r in records:
        r["pdf"] = f"/documents/{r['certificate']}" if r.get("certificate") else None
        for key in ("due", "issued", "expires_printed", "expires_by_rule", "as_of"):
            if r.get(key):
                r[key] = r[key][:10]
    return records


@app.get("/compliance")
def get_compliance(
    session: SessionDep,
    building: str | None = None,
    status: str | None = None,
    check: str | None = None,
    as_of: date | None = None,
):
    """The compliance register: every required check, its current certificate and status.
    status = missing, overdue, due_soon or in_date. check = GAS, FRA, EICR ..."""
    _, register = compliance_register(session, as_of)
    if building:
        register = register[register["building_id"] == building]
    if status:
        register = register[register["status"] == status]
    if check:
        register = register[register["compliance_type"] == check.upper()]
    counts = register["status"].value_counts().to_dict()
    return {"as_of": str(as_of or date.today()), "counts": counts, "items": with_links(as_records(register))}


@app.get("/compliance/expiring")
def get_expiring(session: SessionDep, days: int = 30, as_of: date | None = None):
    """Certificates that run out in the next N days (book the contractor now).
    Already overdue ones are in /compliance?status=overdue."""
    _, register = compliance_register(session, as_of)
    soon = compliance.expiring(register, days)
    return {"as_of": str(as_of or date.today()), "days": days, "count": len(soon),
            "items": with_links(as_records(soon))}  # fmt: skip


@app.get("/compliance/matrix")
def get_matrix(session: SessionDep, as_of: date | None = None):
    """Estate-wide view: for each building and each check, the worst status."""
    tables, register = compliance_register(session, as_of)
    grid = compliance.matrix(register, tables["types"], tables["buildings"])
    scores = compliance.building_scores(register)
    return {
        "as_of": str(as_of or date.today()),
        "matrix": grid.to_dict(orient="index"),
        "compliance_percent": scores["compliance_%"].to_dict(),
    }


@app.get("/compliance/types")
def get_compliance_types(session: SessionDep):
    """What the law requires, how often, and why."""
    return rows(session, "SELECT * FROM compliancetype ORDER BY code")


@app.get("/compliance/history/{entity_id}")
def get_certificate_history(entity_id: str, session: SessionDep):
    """The golden thread for one asset or building: EVERY certificate ever filed
    (current, superseded and withdrawn), oldest first, plus the audit log entries."""
    certs = rows(
        session,
        "SELECT * FROM certificate WHERE entity_id = :e ORDER BY compliance_type, issued",
        e=entity_id,
    )
    if not certs:
        raise HTTPException(status_code=404, detail=f"No certificates for {entity_id}")
    ids = [c["id"] for c in certs]
    log = [
        r
        for r in rows(session, "SELECT * FROM audit_log WHERE table_name = 'certificate' ORDER BY id")
        if r["record_id"] in ids
    ]
    return {"entity_id": entity_id, "certificates": certs, "audit_log": log}


# ---------------------------------------------------------------
# MODULE 7: BIM-to-FM handover validator
# ---------------------------------------------------------------
MAX_IFC_MB = 5 if PUBLIC_DEMO else 100  # plenty for one building model; free hosting has little memory


@app.get("/handover/requirements")
def get_handover_requirements():
    """Download the IDS file: the agreed list of data every asset must carry at handover."""
    return FileResponse(handover.IDS_PATH, media_type="application/xml", filename=handover.IDS_PATH.name)


@app.post("/handover/validate")
def validate_handover(file: UploadFile, report: Literal["json", "html", "pdf"] = "json"):
    """Upload an IFC model; get back PASS or FAIL against the handover requirements.
    report=json (default) for programs, html or pdf for people."""
    if not (file.filename or "").lower().endswith(".ifc"):
        raise HTTPException(status_code=400, detail="Please upload an .ifc file")
    content = file.file.read(MAX_IFC_MB * 1024 * 1024 + 1)  # never read more than we accept
    if len(content) > MAX_IFC_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"IFC file is larger than {MAX_IFC_MB} MB")

    with tempfile.TemporaryDirectory() as folder:
        ifc_path = Path(folder) / Path(file.filename).name
        ifc_path.write_bytes(content)
        try:
            model = ifcopenshell.open(str(ifc_path))
        except Exception as error:  # not a readable IFC file
            raise HTTPException(status_code=400, detail=f"Could not read the IFC file: {error}") from error

        if report == "json":
            _, results, specs = handover.validate(model)
            failures = results[results["status"] == "fail"]
            return {
                "file": file.filename,
                **handover.summarise(results, specs),
                "asset_types": as_records(specs),
                "failures": as_records(failures[["asset", "req_id", "requirement", "reason", "global_id"]]),
            }
        _, _, _, out_dir = handover_report.run(ifc_path, Path(folder) / "report")
        if report == "html":
            return HTMLResponse((out_dir / "handover_report.html").read_text(encoding="utf-8"))
        return Response(
            (out_dir / "handover_report.pdf").read_bytes(),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{ifc_path.stem}_handover.pdf"'},
        )


# ---------------------------------------------------------------
# MODULE 8: what the dashboard and the 3D viewer ask for
# ---------------------------------------------------------------
MODEL_FILES = {
    "campus": Path("data/raw/ifc/campus.ifc"),
    "handover": Path("data/raw/ifc/campus_handover.ifc"),
}
LIVE_WINDOW = timedelta(seconds=60)  # a live reading older than this is not "now" any more
STALE_AFTER = timedelta(hours=1)  # a recorded reading older than this does not count as current


def newest_live(session):
    """When did the last live MQTT reading arrive? (None = never)"""
    received = session.exec(select(func.max(LiveReading.received_at))).one()
    return as_utc(received) if received else None


def is_live(session):
    newest = newest_live(session)
    return newest is not None and datetime.now(UTC) - newest < LIVE_WINDOW


def latest_value(session, sensor_id, at, live):
    """The newest reading of one sensor: from the live stream, or recorded at the moment `at`.
    Returns None if the sensor was silent, so old numbers are never shown as current."""
    if live:
        table, clock, now, max_age = LiveReading, LiveReading.received_at, datetime.now(UTC), LIVE_WINDOW
    else:
        table, clock, now, max_age = Reading, Reading.timestamp, at, STALE_AFTER
    return session.exec(
        select(table)
        .where(table.sensor_id == sensor_id, clock <= now, clock >= now - max_age)
        .order_by(desc(clock))
    ).first()


def choose_moment(session, at):
    """Returns (moment, source). No `at` = live if the stream is running, otherwise the last recorded moment.
    The public website has no stream. It replays a school week instead, and calls it "simulated"."""
    if at is not None:
        return as_utc(at), "recorded"
    if is_live(session):
        return None, "live"
    if PUBLIC_DEMO:
        return demo_clock.moment(datetime.now(UTC)), "simulated"
    last = session.exec(select(func.max(Reading.timestamp))).one()
    return (as_utc(last) if last else None), "recorded"


@app.get("/twin/status")
def twin_status(session: SessionDep):
    """Is the live stream running, and which dates have recorded data?"""
    first, last = session.exec(select(func.min(Reading.timestamp), func.max(Reading.timestamp))).one()
    return {
        "live": is_live(session),
        "last_live_reading": newest_live(session),
        "history_start": as_utc(first) if first else None,
        "history_end": as_utc(last) if last else None,
    }


@app.get("/twin/rooms")
def twin_rooms(session: SessionDep, at: datetime | None = None):
    """Every room with its temperature, CO2 and people at one moment (default: now).
    This is what colours the 3D model."""
    at, source = choose_moment(session, at)
    sensors = {}
    for s in session.exec(select(Sensor).where(Sensor.room_id.is_not(None))):
        sensors.setdefault(s.room_id, {})[s.measure] = s.id
    result = []
    for room in session.exec(select(Room).order_by(Room.id)):
        entry = {"id": room.id, "name": room.name, "building_id": room.building_id, "timestamp": None}
        mine = sensors.get(room.id, {})
        entry["has_sensors"] = bool(mine)
        for field, measure in (("temperature", "ZoneTemp"), ("co2", "CO2"), ("people", "Occ")):
            reading = latest_value(session, mine[measure], at, source == "live") if measure in mine else None
            entry[field] = reading.value if reading else None
            if reading:
                entry["timestamp"] = as_utc(reading.timestamp)
        result.append(entry)
    return {"source": source, "at": at, "rooms": result}


@app.get("/twin/rooms/{room_id}/trend")
def twin_room_trend(room_id: str, session: SessionDep, at: datetime | None = None, hours: int = 24):
    """The last hours of every measure in one room, up to one moment (default: now)."""
    if session.get(Room, room_id) is None:
        raise HTTPException(status_code=404, detail=f"No room called {room_id}")
    at, source = choose_moment(session, at)
    trend = {}
    for sensor in session.exec(select(Sensor).where(Sensor.room_id == room_id)):
        if source == "live":  # the replay may have been restarted: keep the newest value for each time
            since = datetime.now(UTC) - timedelta(minutes=10)
            query = (
                select(LiveReading.timestamp, LiveReading.value)
                .where(LiveReading.sensor_id == sensor.id, LiveReading.received_at >= since)
                .order_by(LiveReading.received_at)
            )
        else:
            query = select(Reading.timestamp, Reading.value).where(
                Reading.sensor_id == sensor.id,
                Reading.timestamp <= at,
                Reading.timestamp > at - timedelta(hours=hours),
            )
        points = {as_utc(t): v for t, v in session.exec(query)}
        trend[sensor.measure] = [{"timestamp": t, "value": points[t]} for t in sorted(points)]
    return {"source": source, "at": at, "trend": trend}


@app.get("/rooms/{room_id}/work-orders")
def get_room_work_orders(room_id: str, session: SessionDep, before: datetime | None = None):
    """Repair jobs raised for one room, newest first. before = only jobs already raised by then."""
    if session.get(Room, room_id) is None:
        raise HTTPException(status_code=404, detail=f"No room called {room_id}")
    query = select(WorkOrder).where(WorkOrder.room_id == room_id).order_by(desc(WorkOrder.raised))
    if before:
        query = query.where(WorkOrder.raised <= as_utc(before))
    return session.exec(query).all()


@app.get("/assets")
def list_assets(session: SessionDep, building_id: str | None = None):
    """All equipment on the campus."""
    query = select(Asset).order_by(Asset.id)
    if building_id:
        query = query.where(Asset.building_id == building_id)
    return session.exec(query).all()


# ---------------------------------------------------------------
# MODULE 9: what the chat assistant asks for
# ---------------------------------------------------------------
@app.get("/work-orders")
def list_work_orders(session: SessionDep, status: str | None = None, limit: int = 500):
    """Repair jobs of the whole campus, newest first. status = Open, On Hold, Completed or Cancelled."""
    query = select(WorkOrder).order_by(desc(WorkOrder.raised)).limit(limit)
    if status:
        query = query.where(WorkOrder.status == status)
    return session.exec(query).all()


@app.get("/models/{name}")
def get_model(name: Literal["campus", "handover"]):
    """Download a building model (IFC) for the 3D viewer."""
    return FileResponse(MODEL_FILES[name], media_type="application/x-step", filename=MODEL_FILES[name].name)
