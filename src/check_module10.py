"""Module 10: is every part of the running system working? Run it after "docker compose up":

    docker compose exec api python src/check_module10.py

It checks the API, the dashboard, the sensor post office (MQTT), and that live readings really arrive.
"""

import socket
import sys
import time

import httpx

results = []


def check(name, test, seconds=60):
    """Try again until it works or the time is up: containers need a moment to start."""
    give_up = time.monotonic() + seconds
    while True:
        try:
            ok, detail = test()
        except (OSError, httpx.HTTPError) as error:
            ok, detail = False, repr(error)
        if ok or time.monotonic() > give_up:
            break
        time.sleep(2)
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")


def api():
    health = httpx.get("http://api:8000/health").raise_for_status().json()
    return health["rooms"] > 0, f"{health['rooms']} rooms in the database"


def dashboard():
    answer = httpx.get("http://dashboard:8501/_stcore/health")
    return answer.text.strip() == "ok", answer.text.strip()


def mqtt():
    socket.create_connection(("mqtt", 1883), timeout=3).close()
    return True, ""


def live():
    status = httpx.get("http://api:8000/twin/status").raise_for_status().json()
    return status["live"], f"last live reading: {status['last_live_reading']}"


if __name__ == "__main__":
    check("API answers and has data", api)
    check("Dashboard answers", dashboard)
    check("MQTT broker is open", mqtt)
    check("Live readings reach the database", live, seconds=120)
    print(f"\n{sum(results)} of {len(results)} checks passed.")
    sys.exit(0 if all(results) else 1)
