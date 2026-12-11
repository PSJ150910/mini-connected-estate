"""Module 5, Lesson 1: BASELINES - what "normal" looks like.

A baseline answers: "at 10:00 on a school Tuesday, how much electricity does Block A
normally use?" We build one for every building meter and every room temperature,
for every (type of day, time of day) slot.

Why 15-minute slots and not whole hours? Our first try used hours, and every Friday
at 15:00 looked like a fault! Lessons end at 15:30, so the 15:00 hour is half full,
half empty, and its "normal" value fell in the gap between the two. A real school
bell does not ring on the hour, so the baseline must follow the 15-minute readings.

Two numbers per slot:
  expected = the MEDIAN reading in that slot  (the middle value, not fooled by spikes)
  spread   = how much readings normally wobble around it (robust standard deviation)

Run with:  uv run python src/baselines.py
Creates:   data/processed/baseline_energy.parquet, data/processed/baseline_temp.parquet,
           reports/figures/baseline_energy.png
"""

import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
FIGURES = ROOT / "reports" / "figures"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'twin.db'}")

HOLIDAYS = [
    ("2026-03-30", "2026-04-10"),  # Easter
    ("2026-05-25", "2026-05-29"),  # Half term
    ("2026-07-22", "2026-08-31"),  # Summer
]
# Building meters only (the solar panels MAKE energy, they are not a "use" meter)
METERS = {
    "MTR_BLKA_ELEC_kWh": "B1",
    "MTR_BLKB_ELEC_kWh": "B2",
    "MTR_BLKC_ELEC_kWh": "B3",
}


def day_kind(timestamps):
    """'Monday'...'Friday' on a school day, 'Closed' on weekends and holidays.

    The plan says "by hour and weekday". We found a holiday Monday looks exactly like
    a Sunday (empty school), so all closed days share one baseline.
    """
    ts = pd.DatetimeIndex(timestamps).tz_localize(None)
    kind = pd.Series(ts.day_name(), index=range(len(ts)))
    closed = ts.day_of_week >= 5
    for start, end in HOLIDAYS:
        closed |= (ts.normalize() >= start) & (ts.normalize() <= end)
    kind[closed] = "Closed"
    return kind.to_numpy()


def load_readings(measures):
    """Readings for some measures, as one long table with room / asset / building columns."""
    engine = create_engine(DATABASE_URL)
    names = ", ".join(f"'{m}'" for m in measures)
    query = f"""
        SELECT r.sensor_id, r.timestamp, r.value, s.measure, s.room_id, s.asset_id,
               COALESCE(room.building_id, asset.building_id) AS building_id
        FROM reading r
        JOIN sensor s ON s.id = r.sensor_id
        LEFT JOIN room ON room.id = s.room_id
        LEFT JOIN asset ON asset.id = s.asset_id
        WHERE s.measure IN ({names})
    """
    table = pd.read_sql(query, engine)
    table["timestamp"] = pd.to_datetime(table["timestamp"], utc=True, format="ISO8601")
    table["hour"] = table["timestamp"].dt.hour
    table["time"] = table["timestamp"].dt.strftime(
        "%H:%M"
    )  # the 15-minute slot, "15:15"
    table["day_kind"] = day_kind(table["timestamp"])
    return table.sort_values(["sensor_id", "timestamp"]).reset_index(drop=True)


def robust_spread(values):
    """Robust standard deviation: 1.4826 x the median distance from the median (MAD).

    A normal standard deviation is pulled up by the very faults we want to find.
    The MAD ignores a few crazy values, so the baseline stays honest.
    """
    mad = (values - values.median()).abs().median()
    return 1.4826 * mad


def build_baseline(readings):
    """One row per (sensor, day kind, 15-minute slot): expected value and normal spread."""
    grouped = readings.groupby(["sensor_id", "day_kind", "time"])["value"]
    baseline = grouped.agg(expected="median", samples="count").reset_index()
    baseline["spread"] = grouped.apply(robust_spread).to_numpy()
    return baseline


def energy_readings():
    meters = load_readings(["kWh"])
    return meters[meters["sensor_id"].isin(METERS)].copy()


def temperature_readings():
    return load_readings(["ZoneTemp"])


def plot_energy_baseline(baseline):
    """A heatmap per building: rows = type of day, columns = hour, colour = normal kWh."""
    import plotly.express as px

    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Closed"]
    baseline = baseline.assign(
        building=baseline["sensor_id"].map(METERS),
        hour=baseline["time"].str[:2].astype(int),
    )
    fig = px.density_heatmap(
        baseline,
        x="hour",
        y="day_kind",
        z="expected",
        facet_col="building",
        histfunc="avg",
        nbinsx=24,
        category_orders={"day_kind": order},
        color_continuous_scale="Blues",
        template="simple_white",
        labels={"expected": "kWh per 15 min", "day_kind": "", "hour": "Hour"},
        title="Energy baseline: normal electricity use per 15 minutes",
    )
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.write_html(FIGURES / "baseline_energy.html")
    try:  # PNG export needs kaleido + Chrome; the HTML version always works
        fig.write_image(FIGURES / "baseline_energy.png", width=1200, height=420)
    except (ImportError, RuntimeError, ValueError) as problem:
        print(f"(PNG not saved: {problem}. The HTML chart is fine.)")


if __name__ == "__main__":
    PROCESSED.mkdir(parents=True, exist_ok=True)

    energy = build_baseline(energy_readings())
    energy.to_parquet(PROCESSED / "baseline_energy.parquet", index=False)
    print(f"Energy baseline: {len(energy)} slots (3 meters x 6 day kinds x 96 slots)")

    temps = build_baseline(temperature_readings())
    temps.to_parquet(PROCESSED / "baseline_temp.parquet", index=False)
    print(
        f"Temperature baseline: {len(temps)} slots (15 rooms x 6 day kinds x 96 slots)"
    )

    plot_energy_baseline(energy)
    a = energy[energy["sensor_id"] == "MTR_BLKA_ELEC_kWh"].set_index(
        ["day_kind", "time"]
    )
    print("\nBlock A, normal kWh per 15 minutes:")
    for kind, time, note in [
        ("Tuesday", "03:00", "empty building"),
        ("Tuesday", "10:00", "lessons"),
        ("Friday", "15:15", "last lesson"),
        ("Friday", "15:30", "school out"),
        ("Closed", "10:00", "weekend/holiday"),
    ]:
        print(f"  {kind:8} {time}  {a.loc[(kind, time), 'expected']:5.2f}  ({note})")
    print(
        "Saved data/processed/baseline_*.parquet and reports/figures/baseline_energy.html"
    )
