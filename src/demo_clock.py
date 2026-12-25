"""THE DEMO CLOCK: "live" readings for the public website, which has no sensors and no MQTT (Module 10).

On the laptop src/live_publisher.py plays old readings over MQTT as if they happen now. The free server is too
small for that. So it uses a clock instead: every real moment points to a moment in one recorded school week.
The API then shows the readings of that moment. Nothing is stored, and every visitor sees the same.

The website always calls this a simulation, because it is one.
"""

from datetime import UTC, datetime, timedelta

MONDAY = datetime(2026, 6, 1, tzinfo=UTC)  # an ordinary school week, Monday to Friday
DAYS = 5
OPENS, CLOSES = 6, 20  # nights are skipped, because almost nothing happens
STEP = timedelta(minutes=15)  # the sensors measure every 15 minutes
SECONDS_PER_STEP = 5  # so one school day takes about 5 minutes
STEPS_PER_DAY = (CLOSES - OPENS) * 4


def moment(now):
    """Which moment of the recorded week do we show at the real time `now`?"""
    step = int(now.timestamp() // SECONDS_PER_STEP) % (DAYS * STEPS_PER_DAY)  # after Friday comes Monday again
    day, step_of_day = divmod(step, STEPS_PER_DAY)
    return MONDAY + timedelta(days=day, hours=OPENS) + step_of_day * STEP
