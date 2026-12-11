"""Module 5, Lesson 3c: break something ON PURPOSE in the live stream, to test the alarms.

Usage:
  uv run python src/inject_fault.py ahu-left-on            (AHU-01 fan stuck on)
  uv run python src/inject_fault.py room-overheat B1-102   (Classroom 2 heating stuck on)
  uv run python src/inject_fault.py sensor-freeze          (Classroom 1 CO2 sensor frozen)
  uv run python src/inject_fault.py building-offline B3    (Block C network down)
  uv run python src/inject_fault.py clear                  (everything back to normal)

Testing alarms by injecting faults is how real teams prove monitoring works
(it is sometimes called "chaos testing").
"""

import argparse
import json
from datetime import UTC, datetime

import paho.mqtt.client as mqtt

FAULTS = ["ahu-left-on", "room-overheat", "sensor-freeze", "building-offline", "clear"]

parser = argparse.ArgumentParser()
parser.add_argument("fault", choices=FAULTS)
parser.add_argument(
    "target", nargs="?", default=None, help="asset, room, sensor or building ID"
)
parser.add_argument("--broker", default="localhost")
args = parser.parse_args()

now = datetime.now(UTC)
message = {"fault": args.fault, "target": args.target, "injected_at": now.isoformat()}
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fault-injector")
client.connect(args.broker, 1883)
client.loop_start()
client.publish("campus/control/fault", json.dumps(message), qos=1).wait_for_publish(
    timeout=5
)
client.loop_stop()
client.disconnect()
print(
    f"Sent '{args.fault}' {args.target or '(default target)'} at {now.astimezone():%H:%M:%S}."
    " Watch the subscriber window: an alert should appear within a minute."
)
