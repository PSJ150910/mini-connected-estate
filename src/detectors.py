"""Module 5, Lesson 2: the DETECTION RULES, in one place.

The same rules are used twice:
  - on six months of history (src/detect_history.py), to prove they find the hidden faults
  - on the live stream (src/live_subscriber.py), to raise alerts within seconds

Each rule is simple enough to explain to a facilities manager in one sentence.
"""

import pandas as pd

# ---------------------------------------------------------------
# THE RULES AND THEIR SETTINGS ("thresholds")
# Changing a number here changes both history and live detection.
# ---------------------------------------------------------------
Z_LIMIT = 4.0  # how many "normal wobbles" away from expected counts as unusual
MIN_SPREAD = {"kWh": 0.3, "ZoneTemp": 0.3}  # never trust a spread smaller than this
ENERGY_MIN_EXCESS_KWH = 1.0  # ignore tiny excesses, even if statistically odd
ENERGY_MIN_READINGS = 2  # 2 readings in a row = 30 minutes (one odd reading is noise)
TEMP_MIN_EXCESS_C = 2.0
TEMP_MIN_READINGS = 4  # 1 hour
FLATLINE_READINGS = {
    "CO2": 8,
    "kWh": 8,
    "ZoneTemp": 16,
}  # same value this many times = stuck
SILENT_HOURS = 2  # a building with no data for this long has lost its connection
DRIFT_C_PER_WEEK = 0.4  # warming faster than this, relative to neighbours, is a trend
HEATING_MONTHS = {
    1,
    2,
    3,
    4,
    10,
    11,
    12,
}  # overheating only wastes gas when heating is on

RULES = {
    "ENERGY-HIGH": "Building uses much more electricity than normal for this hour and day",
    "TEMP-HIGH": "Room is much warmer than its neighbours, compared with normal",
    "FLATLINE": "Sensor keeps sending exactly the same number: it is probably stuck",
    "SILENT": "No data arrived from the building: network or BMS problem",
    "DRIFT": "Room is getting warmer week after week compared with its neighbours",
    "ML-ODD": "The machine learning model finds this combination of readings unusual",
}


def z_score(value, expected, spread, measure):
    """How unusual is a reading? 0 = exactly normal, 4 = very unusual.

    z = (value - expected) / spread
    Example: expected 6 kWh, spread 0.4, reading 8 kWh -> z = (8 - 6) / 0.4 = 5
    """
    return (value - expected) / spread.clip(lower=MIN_SPREAD.get(measure, 0.3))


def add_neighbour_difference(temps):
    """Room temperature MINUS the middle (median) temperature of its building at the same time.

    Why: in July every room is warm because of the weather. Comparing a room with its
    neighbours cancels the weather out, so only a problem in THAT room stands out.
    """
    temps = temps.copy()
    middle = temps.groupby(["building_id", "timestamp"])["value"].transform("median")
    temps["raw_value"] = temps["value"]
    temps["value"] = temps["value"] - middle
    return temps


def group_into_episodes(flagged, max_gap_minutes=30):
    """Join flagged readings of one sensor that are close in time into ONE episode.

    100 unusual readings in a row are one problem, not 100 alerts.
    """
    if flagged.empty:
        return []
    flagged = flagged.sort_values(["sensor_id", "timestamp"])
    gap = flagged.groupby("sensor_id")["timestamp"].diff() > pd.Timedelta(
        minutes=max_gap_minutes
    )
    new_sensor = flagged["sensor_id"] != flagged["sensor_id"].shift()
    flagged = flagged.assign(episode=(gap | new_sensor).cumsum())
    return [group for _, group in flagged.groupby("episode")]


def flatline_runs(readings, measure):
    """Find runs where a sensor repeats exactly the same value many times."""
    need = FLATLINE_READINGS[measure]
    readings = readings.sort_values(["sensor_id", "timestamp"])
    changed = (readings["value"] != readings["value"].shift()) | (
        readings["sensor_id"] != readings["sensor_id"].shift()
    )
    readings = readings.assign(run=changed.cumsum())
    size = readings.groupby("run")["value"].transform("size")
    return readings[size >= need]
