"""Module 5, Lesson 3a: pretend to be the school's BMS, sending readings LIVE over MQTT.

MQTT in one minute:
  - A BROKER (Mosquitto, in Docker) is a post office.
  - A PUBLISHER sends messages to a TOPIC, like an address: campus/B1/MTR_BLKA_ELEC_kWh
  - A SUBSCRIBER tells the broker "send me everything under campus/#" and gets each
    message within milliseconds. Publisher and subscriber never talk directly.
  This is how real buildings stream sensor data (it is light enough for tiny devices).

This script replays our historical readings as if they were happening now:
one 15-minute step every --every seconds (default 2), so a whole school day takes ~3 minutes.
It also LISTENS on campus/control/fault, so src/inject_fault.py can break things on purpose.

Run with:  uv run python src/live_publisher.py --start "2026-06-02 16:00"
Stop with: Ctrl+C
"""

import argparse
import json
import time
from datetime import UTC, datetime

import paho.mqtt.client as mqtt
import pandas as pd
from sqlalchemy import create_engine, text

from baselines import DATABASE_URL

CONTROL_TOPIC = "campus/control/fault"
faults = {}  # the faults switched on right now, e.g. {"ahu-left-on": "AHU-01"}
DEFAULT_TARGET = {
    "ahu-left-on": "AHU-01",
    "room-overheat": "B1-101",
    "sensor-freeze": "BLKA_GF_CLS01_CO2",
    "building-offline": "B3",
}
frozen_values = {}


def topic_for(building_id, sensor_id):
    """MQTT topics should not contain spaces, so 'Block C Staff Rm_CO2' -> 'Block_C_Staff_Rm_CO2'."""
    return f"campus/{building_id}/{sensor_id.replace(' ', '_')}"


def load(start, days):
    engine = create_engine(DATABASE_URL)
    end = pd.Timestamp(start) + pd.Timedelta(days=days)
    query = text("""
        SELECT r.sensor_id, r.timestamp, r.value, s.measure, s.room_id, s.asset_id,
               COALESCE(room.building_id, asset.building_id) AS building_id
        FROM reading r JOIN sensor s ON s.id = r.sensor_id
        LEFT JOIN room ON room.id = s.room_id LEFT JOIN asset ON asset.id = s.asset_id
        WHERE r.timestamp >= :start AND r.timestamp < :end
    """)  # text() + :names works the same on SQLite and PostgreSQL
    start, end = pd.Timestamp(start, tz="UTC"), end.tz_localize("UTC")
    table = pd.read_sql(
        query,
        engine,
        params={"start": start.to_pydatetime(), "end": end.to_pydatetime()},
    )
    table["timestamp"] = pd.to_datetime(table["timestamp"], utc=True, format="ISO8601")
    return table.sort_values("timestamp")


def on_control(client, userdata, message):
    """Someone published to campus/control/fault: switch a fault on or off."""
    command = json.loads(message.payload)
    name = command["fault"]
    if name == "clear":
        faults.clear()
        frozen_values.clear()
        print("\n>>> All faults cleared\n")
        return
    faults[name] = command.get("target") or DEFAULT_TARGET[name]
    print(f"\n>>> FAULT ON: {name} ({faults[name]}) at {datetime.now():%H:%M:%S}\n")


def apply_faults(tick, building_of):
    """Change this step's readings the way a real fault would."""
    tick = tick.copy()
    if (
        "ahu-left-on" in faults
    ):  # AHU fan stuck ON: fan status 1, building uses more power
        ahu = faults["ahu-left-on"]
        on_fan = (tick["asset_id"] == ahu) & (tick["measure"] == "FanStatus")
        tick.loc[on_fan, "value"] = 1
        meter = (
            (tick["measure"] == "kWh")
            & (tick["building_id"] == building_of[ahu])
            & (tick["sensor_id"].str.startswith("MTR"))
        )
        tick.loc[meter, "value"] += (
            4.0  # a big AHU fan uses ~16 kW = 4 kWh per 15 minutes
        )
    if "room-overheat" in faults:  # heating valve stuck open: room 5 C warmer
        hot = (tick["room_id"] == faults["room-overheat"]) & (
            tick["measure"] == "ZoneTemp"
        )
        tick.loc[hot, "value"] += 5.0
    if "sensor-freeze" in faults:  # sensor keeps sending its last value
        sensor = faults["sensor-freeze"]
        rows = tick["sensor_id"] == sensor
        if rows.any():
            frozen_values.setdefault(sensor, float(tick.loc[rows, "value"].iloc[0]))
            tick.loc[rows, "value"] = frozen_values[sensor]
    if (
        "building-offline" in faults
    ):  # network cable cut: nothing arrives from that building
        tick = tick[tick["building_id"] != faults["building-offline"]]
    return tick


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--start", default="2026-06-02 16:00", help="first moment to replay (UTC)"
    )
    parser.add_argument(
        "--days", type=float, default=3, help="how many days of data to replay"
    )
    parser.add_argument(
        "--every", type=float, default=2.0, help="real seconds per 15-minute step"
    )
    parser.add_argument("--broker", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()

    data = load(args.start, args.days)
    building_of = (
        data.dropna(subset=["asset_id"])
        .drop_duplicates("asset_id")
        .set_index("asset_id")["building_id"]
        .to_dict()
    )
    print(
        f"Loaded {len(data):,} readings, {data['timestamp'].nunique()} steps of 15 minutes"
    )

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="bms-gateway")
    client.on_message = on_control
    client.connect(args.broker, args.port)
    client.subscribe(CONTROL_TOPIC)
    client.loop_start()  # handle network traffic in the background

    try:
        for timestamp, tick in data.groupby("timestamp"):
            tick = apply_faults(tick, building_of)
            for row in tick.itertuples():
                payload = {
                    "sensor_id": row.sensor_id,
                    "timestamp": timestamp.isoformat(),
                    "value": row.value,
                    "sent_at": datetime.now(UTC).isoformat(),
                }
                # QoS 1 = "at least once": the broker confirms it got the message
                client.publish(
                    topic_for(row.building_id, row.sensor_id),
                    json.dumps(payload),
                    qos=1,
                )
            active = ", ".join(f"{k}:{v}" for k, v in faults.items()) or "none"
            print(
                f"{timestamp:%a %d %b %H:%M}  sent {len(tick):3} readings   faults: {active}"
            )
            time.sleep(args.every)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
