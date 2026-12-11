"""Module 5, Lesson 3b: the twin LISTENS to the live stream and raises alerts within seconds.

For every message from the broker it:
  1. stores the reading (table 'livereading')
  2. once a whole 15-minute step has arrived for a building, runs the SAME rules as
     src/detect_history.py against the SAME baselines (src/baselines.py)
  3. opens an alert in the 'alert' table (source = "live"), or updates the open one
A watchdog also checks every few seconds that each building is still talking (rule SILENT).

Run with:  uv run python src/live_subscriber.py
(needs Mosquitto running:  docker compose up -d mqtt)
"""

import argparse
import json
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime

import paho.mqtt.client as mqtt
import pandas as pd
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine, select

import baselines as bl
import detectors as d
from energy_factors import electricity_cost, heating_waste
from models import Alert, LiveReading, Room, Sensor

SILENT_SECONDS = (
    30  # live: a building quiet for 30 s (= 15 missed steps at 2 s each) is offline
)


class LiveTwin:
    def __init__(self, database_url):
        self.engine = create_engine(database_url)
        SQLModel.metadata.create_all(
            self.engine, tables=[LiveReading.__table__, Alert.__table__]
        )
        self.make_hypertable()
        self.lock = (
            threading.Lock()
        )  # MQTT thread and watchdog thread share the state below
        with Session(self.engine) as session:
            rooms = {r.id: r.building_id for r in session.exec(select(Room)).all()}
            from models import Asset

            assets = {a.id: a.building_id for a in session.exec(select(Asset)).all()}
            self.sensors = {
                s.id: {
                    "measure": s.measure,
                    "room_id": s.room_id,
                    "asset_id": s.asset_id,
                    "building_id": rooms.get(s.room_id) or assets.get(s.asset_id),
                }
                for s in session.exec(select(Sensor)).all()
            }
        self.expected_per_building = defaultdict(int)
        for info in self.sensors.values():
            self.expected_per_building[info["building_id"]] += 1
        self.energy_base = self.load_baseline("baseline_energy.parquet")
        self.temp_base = self.load_baseline("baseline_temp_vs_neighbours.parquet")
        self.pending = defaultdict(dict)  # building -> {timestamp: {sensor: value}}
        self.counters = defaultdict(int)  # (rule, sensor) -> unusual readings in a row
        self.repeats = {}  # sensor -> (last value, how many times in a row)
        self.open_alert = {}  # (rule, sensor or building) -> alert id still going on
        self.last_seen = {}  # building -> real time of last message
        self.stats = defaultdict(float)  # extra kWh etc. per open alert

    def make_hypertable(self):
        """In PostgreSQL + TimescaleDB, turn livereading into a hypertable (time-partitioned)."""
        if self.engine.dialect.name != "postgresql":
            return
        with self.engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
            conn.execute(
                text(
                    "SELECT create_hypertable('livereading', 'received_at', "
                    "if_not_exists => TRUE, migrate_data => TRUE)"
                )
            )

    @staticmethod
    def load_baseline(name):
        table = pd.read_parquet(bl.PROCESSED / name)
        return {
            (r.sensor_id, r.day_kind, r.time): (r.expected, r.spread)
            for r in table.itertuples()
        }

    # ---------------- MQTT callbacks ----------------
    def on_connect(self, client, userdata, flags, reason_code, properties):
        client.subscribe(
            "campus/+/#", qos=1
        )  # + = any building, # = everything below it
        print("Connected to the broker, listening to campus/+/# ...")

    def on_message(self, client, userdata, message):
        if message.topic.startswith("campus/control"):
            return
        reading = json.loads(message.payload)
        sensor_id = reading["sensor_id"]
        info = self.sensors.get(sensor_id)
        if info is None:
            print(f"Unknown sensor {sensor_id}: add it to the register (Module 2)")
            return
        building = info["building_id"]
        timestamp = pd.Timestamp(reading["timestamp"])
        with self.lock:
            self.last_seen[building] = time.time()
            self.close_if_open("SILENT", building, timestamp)
            steps = self.pending[building]
            steps.setdefault(timestamp, {})[sensor_id] = float(reading["value"])
            # a step is complete when all its sensors arrived, or a newer step started
            for ts in sorted(steps):
                if len(steps[ts]) >= self.expected_per_building[building] or ts < max(
                    steps
                ):
                    self.evaluate(building, ts, steps.pop(ts))

    # ---------------- the rules ----------------
    def evaluate(self, building, timestamp, values):
        now = datetime.now(UTC)
        kind = bl.day_kind([timestamp])[0]
        slot = timestamp.strftime("%H:%M")
        with Session(self.engine) as session:
            session.add_all(
                LiveReading(
                    sensor_id=s,
                    timestamp=timestamp.to_pydatetime(),
                    received_at=now,
                    value=v,
                )
                for s, v in values.items()
            )
            session.commit()

        temps = {
            s: v for s, v in values.items() if self.sensors[s]["measure"] == "ZoneTemp"
        }
        middle = pd.Series(temps).median() if temps else None
        for sensor_id, value in values.items():
            measure = self.sensors[sensor_id]["measure"]
            if sensor_id in bl.METERS:
                self.check_energy(sensor_id, value, kind, slot, timestamp)
            if measure == "ZoneTemp" and middle is not None:
                self.check_temperature(
                    sensor_id, value, value - middle, kind, slot, timestamp
                )
            if measure in d.FLATLINE_READINGS and sensor_id != "PV_ROOF_GEN_kWh":
                self.check_flatline(sensor_id, value, measure, timestamp)

    def check_energy(self, sensor_id, value, kind, slot, timestamp):
        expected, spread = self.energy_base.get((sensor_id, kind, slot), (None, None))
        if expected is None:
            return
        z = (value - expected) / max(spread, d.MIN_SPREAD["kWh"])
        unusual = z > d.Z_LIMIT and value - expected > d.ENERGY_MIN_EXCESS_KWH
        key = ("ENERGY-HIGH", sensor_id)
        if not unusual:
            self.counters[key] = 0
            return self.close_if_open(*key, timestamp)
        self.counters[key] += 1
        self.stats[key] += value - expected
        if self.counters[key] >= d.ENERGY_MIN_READINGS:
            kwh = round(self.stats[key], 1)
            cost, co2 = electricity_cost(kwh)
            self.raise_or_update(
                key,
                timestamp,
                severity="medium",
                value=value,
                expected=expected,
                message=f"{bl.METERS[sensor_id]} is using {value:.1f} kWh per 15 min, normal is "
                f"{expected:.1f} ({kind} {slot}). Extra so far: {kwh} kWh",
                extra_kwh=kwh,
                extra_cost_gbp=cost,
                extra_co2_kg=co2,
            )

    def check_temperature(self, sensor_id, raw, diff, kind, slot, timestamp):
        expected, spread = self.temp_base.get((sensor_id, kind, slot), (None, None))
        if expected is None:
            return
        z = (diff - expected) / max(spread, d.MIN_SPREAD["ZoneTemp"])
        excess = diff - expected
        unusual = z > d.Z_LIMIT and excess > d.TEMP_MIN_EXCESS_C
        key = ("TEMP-HIGH", sensor_id)
        if not unusual:
            self.counters[key] = 0
            return self.close_if_open(*key, timestamp)
        self.counters[key] += 1
        if timestamp.month in d.HEATING_MONTHS:
            self.stats[key] += excess * 0.25  # degree-hours
        if self.counters[key] >= d.TEMP_MIN_READINGS:
            room = self.sensors[sensor_id]["room_id"]
            gas, cost, co2 = heating_waste(room, self.stats[key])
            self.raise_or_update(
                key,
                timestamp,
                severity="high",
                value=raw,
                expected=raw - excess,
                message=f"{room} is {excess:.1f} C warmer than usual compared with its "
                f"neighbours ({raw:.1f} C)",
                extra_kwh=gas,
                extra_cost_gbp=cost,
                extra_co2_kg=co2,
            )

    def check_flatline(self, sensor_id, value, measure, timestamp):
        last, count = self.repeats.get(sensor_id, (None, 0))
        count = count + 1 if value == last else 1
        self.repeats[sensor_id] = (value, count)
        key = ("FLATLINE", sensor_id)
        if count == 1:
            return self.close_if_open(*key, timestamp)
        if count >= d.FLATLINE_READINGS[measure]:
            self.raise_or_update(
                key,
                timestamp,
                severity="high",
                value=value,
                expected=None,
                message=f"{sensor_id} has sent exactly {value:g} {count} times in a row: "
                "sensor probably frozen",
            )

    # ---------------- alerts ----------------
    def raise_or_update(
        self, key, timestamp, severity, value, expected, message, **extra
    ):
        rule, subject = key
        info = self.sensors.get(
            subject, {"building_id": subject, "room_id": None, "asset_id": None}
        )
        readings = self.counters.get(key) or self.repeats.get(subject, (0, 0))[1] or 1
        with Session(self.engine) as session:
            alert = (
                session.get(Alert, self.open_alert[key])
                if key in self.open_alert
                else None
            )
            if alert is None:
                alert = Alert(
                    rule=rule,
                    source="live",
                    severity=severity,
                    building_id=info["building_id"],
                    room_id=info["room_id"],
                    asset_id=info["asset_id"],
                    sensor_id=subject if subject in self.sensors else None,
                    started=timestamp.to_pydatetime(),
                    raised_at=datetime.now(UTC),
                    readings=readings,
                    message=message,
                )
                is_new = True
            else:
                is_new = False
            alert.readings, alert.message = readings, message
            alert.ended = timestamp.to_pydatetime()
            alert.worst_value = (
                value
                if alert.worst_value is None
                else max(alert.worst_value, value or 0)
            )
            alert.expected_value = expected
            for field, amount in extra.items():
                setattr(alert, field, amount)
            session.add(alert)
            session.commit()
            session.refresh(alert)
            self.open_alert[key] = alert.id
        if is_new:
            print(
                f"\n*** ALERT {alert.id} [{rule}] {message}\n"
                f"    raised at {datetime.now():%H:%M:%S}. Details: "
                f"http://127.0.0.1:8000/alerts/{alert.id}/context\n"
            )

    def close_if_open(self, rule, subject, timestamp):
        """The reading is normal again: the alert stops growing (a person still closes it)."""
        key = (rule, subject)
        if key in self.open_alert:
            alert_id = self.open_alert.pop(key)
            self.stats.pop(key, None)
            print(f"    alert {alert_id} [{rule}] back to normal at {timestamp:%H:%M}")

    def watchdog(self):
        """Every 5 seconds: has any building gone quiet?"""
        while True:
            time.sleep(5)
            with self.lock:
                for building, seen in self.last_seen.items():
                    quiet = time.time() - seen
                    key = ("SILENT", building)
                    if quiet > SILENT_SECONDS and key not in self.open_alert:
                        self.raise_or_update(
                            key,
                            pd.Timestamp.now(tz=UTC),
                            severity="high",
                            value=None,
                            expected=None,
                            message=f"{building}: no data for {quiet:.0f} seconds. Every sensor "
                            "stopped together: network or BMS problem",
                        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--broker", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()

    twin = LiveTwin(bl.DATABASE_URL)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="digital-twin")
    client.on_connect = twin.on_connect
    client.on_message = twin.on_message
    client.connect(args.broker, args.port)
    threading.Thread(target=twin.watchdog, daemon=True).start()
    try:
        client.loop_forever()  # wait for messages until Ctrl+C
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
