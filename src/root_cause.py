"""Module 5, Lesson 4: ROOT CAUSE - from an alert to "what is broken, and what do we know about it".

An alert alone says "something is wrong in the Library". A facilities manager needs:
  1. WHICH equipment could cause it (from the Brick model: which AHU feeds the room,
     which boiler heats the building)
  2. EVIDENCE for and against each suspect (are the neighbours on the same AHU fine?
     was it hot at night when the heating should be off?)
  3. The REPAIR HISTORY of those assets and that room (CAFM work orders)
  4. The MANUALS and certificates (documents)
All joined by the one ID per asset we built in Module 2. This is "data in context".

Try it:  uv run python src/root_cause.py 1      (explains alert number 1)
"""

import sys
from datetime import UTC, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd
from rdflib import Graph, Namespace
from sqlmodel import Session, or_, select

from models import (
    Alert,
    Asset,
    Building,
    Document,
    DocumentLink,
    Reading,
    Room,
    Sensor,
    WorkOrder,
)

ROOT = Path(__file__).resolve().parent.parent
BRICK_FILE = ROOT / "data" / "processed" / "campus_brick.ttl"
BRICK = Namespace("https://brickschema.org/schema/Brick#")
SITE = Namespace("urn:greenfield-academy#")


@lru_cache
def brick_graph():
    """Load the Brick model from Module 2 once (make it with src/make_brick.py)."""
    graph = Graph()
    graph.parse(BRICK_FILE, format="turtle")
    return graph


def short(uri):
    return str(uri).split("#")[1]


def ahu_feeding(room_id):
    """Ask the Brick graph (SPARQL): which air handler feeds this room, and which rooms share it?"""
    query = """
        SELECT ?ahu ?other WHERE {
            ?ahu brick:feeds ?zone .
            ?zone brick:hasPart ?room .
            ?zone brick:hasPart ?other .
        }"""
    rows = brick_graph().query(
        query, initNs={"brick": BRICK}, initBindings={"room": SITE[room_id]}
    )
    ahu, others = None, []
    for a, other in rows:
        ahu = short(a)
        if short(other) != room_id:
            others.append(short(other))
    return ahu, sorted(others)


def assets_of_type(session, building_id, asset_type):
    return session.exec(
        select(Asset).where(
            Asset.building_id == building_id, Asset.asset_type == asset_type
        )
    ).all()


def sensor_values(session, sensor_ids, start, end):
    """Readings of some sensors in a time window (history table)."""
    rows = session.exec(
        select(Reading.sensor_id, Reading.timestamp, Reading.value).where(
            Reading.sensor_id.in_(sensor_ids),
            Reading.timestamp >= start,
            Reading.timestamp <= end,
        )
    ).all()
    return pd.DataFrame(rows, columns=["sensor_id", "timestamp", "value"])


# Words in a work order that describe the same symptom as each kind of alert
SYMPTOMS = {
    "TEMP-HIGH": [
        "hot",
        "warm",
        "radiator",
        "heating",
        "valve",
        "temperature",
        "thermostat",
    ],
    "DRIFT": [
        "hot",
        "warm",
        "radiator",
        "heating",
        "valve",
        "temperature",
        "thermostat",
    ],
    "ENERGY-HIGH": ["fan", "left on", "timer", "schedule", "light", "noisy", "running"],
    "FLATLINE": ["sensor", "co2", "bms", "reading", "stuffy"],
    "SILENT": ["bms", "network", "controller", "comms", "offline"],
}


def work_orders_for(
    session, asset_ids=(), room_ids=(), around=None, rule=None, limit=10
):
    """Repair history. Jobs raised DURING the alert that describe the SAME SYMPTOM come first:
    they are probably people complaining about the very problem the twin found."""
    query = (
        select(WorkOrder)
        .where(
            or_(
                WorkOrder.asset_id.in_(list(asset_ids)),
                WorkOrder.room_id.in_(list(room_ids)),
            )
        )
        .order_by(WorkOrder.raised.desc())
    )
    jobs = []
    for wo in session.exec(query).all():
        near = False
        if around and wo.raised:
            raised = as_utc(wo.raised)
            near = (
                around[0] - timedelta(days=3)
                <= raised
                <= (around[1] or around[0]) + timedelta(days=3)
            )
        same_symptom = any(
            word in wo.problem.lower() for word in SYMPTOMS.get(rule, [])
        )
        jobs.append(
            {
                "id": wo.id,
                "raised": wo.raised,
                "status": wo.status,
                "problem": wo.problem,
                "asset_id": wo.asset_id,
                "room_id": wo.room_id,
                "cost": wo.cost,
                "during_alert": near,
                "same_symptom": near and same_symptom,
            }
        )
    # jobs raised during the alert first: they are the most likely to be the same problem
    jobs.sort(
        key=lambda j: (
            not j["same_symptom"],
            not j["during_alert"],
            -(as_utc(j["raised"]).timestamp() if j["raised"] else 0),
        )
    )
    return jobs[:limit]


def documents_for(session, entity_ids):
    query = (
        select(Document, DocumentLink.entity_id)
        .join(DocumentLink, DocumentLink.document_id == Document.id)
        .where(DocumentLink.entity_id.in_(list(entity_ids)))
    )
    return [
        {
            "file": doc.id,
            "type": doc.doc_type,
            "about": entity,
            "next_due": doc.next_due,
            "url": f"/documents/{doc.id}",
        }
        for doc, entity in session.exec(query).all()
    ]


def as_utc(moment):
    """The database wants every time WITH a time zone. Times without one are UTC."""
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


# ---------------------------------------------------------------
# One "explainer" per rule: suspects + evidence
# ---------------------------------------------------------------
def explain_temp_high(session, alert):
    room = session.get(Room, alert.room_id)
    ahu, neighbours = ahu_feeding(alert.room_id)
    boilers = assets_of_type(session, room.building_id, "BLR")
    start, end = alert.started, alert.ended or alert.started
    evidence, suspects = [], []

    # Evidence 1: are the other rooms on the same AHU also hot?
    temp_ids = {
        s.room_id: s.id
        for s in session.exec(
            select(Sensor).where(
                Sensor.measure == "ZoneTemp",
                Sensor.room_id.in_([alert.room_id, *neighbours]),
            )
        ).all()
    }
    # A live alert must be judged on the live readings, not on what history says for that time
    find_values = live_or_history if alert.source == "live" else sensor_values
    values = find_values(session, list(temp_ids.values()), start, end)
    if not values.empty:
        avg = values.groupby("sensor_id")["value"].mean()
        mine = avg.get(temp_ids[alert.room_id])
        others = avg.drop(temp_ids[alert.room_id], errors="ignore")
        evidence.append(
            f"During the alert {room.name} averaged {mine:.1f} C; the other {len(others)} rooms "
            f"fed by {ahu} averaged {others.mean():.1f} C."
        )
        local = mine - others.mean() > 2
        if local:
            evidence.append(
                f"Only this room is hot, so plant that serves many rooms ({ahu}, "
                f"{', '.join(b.id for b in boilers)}) is probably working."
            )
        # Evidence 2: hot at night, when the heating schedule is OFF?
        mine_rows = values[values["sensor_id"] == temp_ids[alert.room_id]]
        night = mine_rows[pd.to_datetime(mine_rows["timestamp"]).dt.hour < 5]
        if len(night) and night["value"].mean() > 19:
            evidence.append(
                f"It stayed at {night['value'].mean():.1f} C between 00:00 and 05:00, when "
                "the heating is off and rooms normally cool to ~16 C: heat is still "
                "getting in."
            )
            if local:
                suspects.append(
                    {
                        "asset_id": None,
                        "name": f"Heating valve / radiators in {room.name}",
                        "likelihood": "high",
                        "why": "Only this room, day and night: a radiator valve stuck OPEN "
                        "is the classic cause. Not in the asset register yet.",
                    }
                )
    for b in boilers:
        suspects.append(
            {
                "asset_id": b.id,
                "name": b.name,
                "likelihood": "low" if suspects else "medium",
                "why": "Heats the whole building; a fault would affect every room.",
            }
        )
    if ahu:
        suspects.append(
            {
                "asset_id": ahu,
                "name": f"Air handling unit {ahu}",
                "likelihood": "low" if suspects else "medium",
                "why": f"Feeds {room.name} and {len(neighbours)} other rooms (Brick model).",
            }
        )
    return suspects, evidence, [alert.room_id]


def explain_energy_high(session, alert):
    ahus = assets_of_type(session, alert.building_id, "AHU")
    start, end = alert.started, alert.ended or alert.started
    fans = {
        s.id: s.asset_id
        for s in session.exec(
            select(Sensor).where(
                Sensor.measure == "FanStatus", Sensor.asset_id.in_([a.id for a in ahus])
            )
        ).all()
    }
    values = live_or_history(session, list(fans), start, end)
    suspects, evidence = [], []
    for sensor_id, asset_id in fans.items():
        on = (
            values[values["sensor_id"] == sensor_id]["value"].mean()
            if not values.empty
            else None
        )
        if on is not None and on > 0.5:
            evidence.append(f"{asset_id} fan was ON during the extra use.")
            suspects.append(
                {
                    "asset_id": asset_id,
                    "name": f"Air handling unit {asset_id}",
                    "likelihood": "high",
                    "why": "Fan running when it should be off (time schedule or BMS override).",
                }
            )
    meters = assets_of_type(session, alert.building_id, "DB")
    for db in meters:
        suspects.append(
            {
                "asset_id": db.id,
                "name": db.name,
                "likelihood": "low",
                "why": "Something on this board is drawing power; check sub-meters.",
            }
        )
    if not evidence:
        evidence.append(
            "No AHU fan was running out of hours: look for lights, heaters or IT left on."
        )
    return suspects, evidence, []


def live_or_history(session, sensor_ids, start, end):
    from models import LiveReading

    rows = session.exec(
        select(LiveReading.sensor_id, LiveReading.timestamp, LiveReading.value).where(
            LiveReading.sensor_id.in_(sensor_ids),
            LiveReading.timestamp >= start,
            LiveReading.timestamp <= end,
        )
    ).all()
    if rows:
        return pd.DataFrame(rows, columns=["sensor_id", "timestamp", "value"])
    return sensor_values(session, sensor_ids, start, end)


def explain_flatline(session, alert):
    evidence = [
        (
            f"The sensor reported exactly {alert.worst_value:g}, {alert.readings:,} times in a row. "
            "Real air always changes a little, so the sensor (or its BMS point) is frozen."
        )
    ]
    suspects = [
        {
            "asset_id": None,
            "name": f"Sensor {alert.sensor_id}",
            "likelihood": "high",
            "why": "Replace or recalibrate the sensor; until then its room is unmonitored.",
        }
    ]
    return suspects, evidence, [alert.room_id] if alert.room_id else []


def explain_silent(session, alert):
    evidence = [
        (
            "Every sensor in the building stopped at the same moment. Sensors do not all break "
            "together, so it is the network or the BMS controller."
        )
    ]
    suspects = [
        {
            "asset_id": None,
            "name": f"BMS controller / network switch in {alert.building_id}",
            "likelihood": "high",
            "why": "Single point that all sensors report through.",
        }
    ]
    return suspects, evidence, []


EXPLAINERS = {
    "TEMP-HIGH": explain_temp_high,
    "DRIFT": explain_temp_high,
    "ENERGY-HIGH": explain_energy_high,
    "FLATLINE": explain_flatline,
    "SILENT": explain_silent,
}


def build_context(session, alert):
    """Everything a person needs to act on one alert, in one answer."""
    alert_copy = alert.model_copy()
    alert_copy.started, alert_copy.ended = as_utc(alert.started), as_utc(alert.ended)
    suspects, evidence, room_ids = EXPLAINERS[alert.rule](session, alert_copy)
    asset_ids = [s["asset_id"] for s in suspects if s["asset_id"]]
    likely = [
        s["asset_id"] for s in suspects if s["asset_id"] and s["likelihood"] != "low"
    ]
    if alert.asset_id and alert.asset_id not in asset_ids:
        asset_ids.append(alert.asset_id)  # e.g. the meter that measured it
    building = session.get(Building, alert.building_id) if alert.building_id else None
    docs = documents_for(
        session, asset_ids + ([alert.building_id] if alert.building_id else [])
    )
    manuals = [d for d in docs if d["type"] == "O&M Manual"]
    missing = [
        a
        for a in likely
        if not any(d["about"] == a and d["type"] == "O&M Manual" for d in docs)
    ]
    if missing:
        evidence.append(
            f"No O&M manual on file for {', '.join(missing)}: a handover gap (Module 7)."
        )
    jobs = work_orders_for(
        session,
        asset_ids,
        room_ids,
        around=(alert_copy.started, alert_copy.ended),
        rule=alert.rule,
        limit=50,
    )
    # most useful first: same symptom, then jobs on the likely suspects or the room, then the rest
    jobs.sort(
        key=lambda j: (
            not j["same_symptom"],
            not (
                j["asset_id"] in likely or (j["room_id"] and j["room_id"] in room_ids)
            ),
            not j["during_alert"],
        )
    )
    jobs = jobs[:10]
    related = [j for j in jobs if j["same_symptom"]]
    if related:
        first = min(related, key=lambda j: j["raised"])
        lead = (as_utc(first["raised"]) - alert_copy.started).total_seconds() / 86400
        statuses = ", ".join(
            f"{j['id']} {j['status']}"
            for j in sorted(related, key=lambda j: j["raised"])
        )
        evidence.append(
            f"People reported the same symptom {len(related)} time(s) during the alert ({statuses}). "
            f"The first report came {lead:.1f} days AFTER the twin could have raised this alert."
        )
    return {
        "alert": alert,
        "where": {
            "building": building,
            "room": session.get(Room, alert.room_id) if alert.room_id else None,
        },
        "suspects": suspects,
        "evidence": evidence,
        "work_orders": jobs,
        "manuals": manuals,
        "documents": docs,
        "cost": {
            "extra_kwh": alert.extra_kwh,
            "extra_cost_gbp": alert.extra_cost_gbp,
            "extra_co2_kg": alert.extra_co2_kg,
        },
    }


if __name__ == "__main__":
    from sqlmodel import create_engine

    engine = create_engine(f"sqlite:///{ROOT / 'data' / 'twin.db'}")
    with Session(engine) as session:
        alert = session.get(Alert, int(sys.argv[1]) if len(sys.argv) > 1 else 1)
        context = build_context(session, alert)
        print(f"ALERT {alert.id} [{alert.rule}] {alert.message}\n")
        print("Suspects:")
        for s in context["suspects"]:
            print(f"  [{s['likelihood']:6}] {s['name']}: {s['why']}")
        print("\nEvidence:")
        for e in context["evidence"]:
            print(f"  - {e}")
        print("\nRepair history (related first):")
        for j in context["work_orders"][:6]:
            flag = (
                "<- same symptom"
                if j["same_symptom"]
                else ("<- during alert" if j["during_alert"] else "")
            )
            print(
                f"  {j['id']} {j['raised']:%d %b} {j['asset_id'] or j['room_id']:7} "
                f"{j['problem'][:38]:38} {j['status']:10} {flag}"
            )
        print("\nManuals:", ", ".join(m["file"] for m in context["manuals"]) or "none")
        c = context["cost"]
        if c["extra_kwh"]:
            print(
                f"Cost: {c['extra_kwh']} kWh extra = £{c['extra_cost_gbp']} and {c['extra_co2_kg']} kg CO2e"
            )
