"""Module 5, Lesson 2: run the detection rules over six months of history.

Run with:  uv run python src/detect_history.py   (after src/baselines.py)
It writes every alert into the 'alert' table and prints a summary.
The check: both hidden faults from Module 1 must be found.
  FAULT-1  Library (B2-202) heating valve stuck open, 9-29 March
  FAULT-2  Science Lab (B2-201) CO2 sensor frozen at 612 ppm from 12 May
"""

from datetime import UTC, datetime

import pandas as pd
from sqlmodel import Session, SQLModel, delete

import baselines as bl
import detectors as d
from energy_factors import electricity_cost, heating_waste
from models import Alert

PROCESSED = bl.PROCESSED


def score(readings, baseline, measure):
    """Attach expected value, spread and z-score to every reading."""
    scored = readings.merge(baseline, on=["sensor_id", "day_kind", "time"], how="left")
    scored["z"] = d.z_score(
        scored["value"], scored["expected"], scored["spread"], measure
    )
    return scored


def make_alert(rule, episode, severity, message, **extra):
    first = episode.iloc[0]
    return Alert(
        rule=rule,
        source="history",
        severity=severity,
        building_id=first.get("building_id"),
        room_id=first.get("room_id"),
        asset_id=first.get("asset_id"),
        sensor_id=first.get("sensor_id"),
        started=episode["timestamp"].min().to_pydatetime(),
        ended=episode["timestamp"].max().to_pydatetime(),
        raised_at=datetime.now(UTC),
        readings=len(episode),
        message=message,
        **extra,
    )


def energy_alerts():
    """Rule ENERGY-HIGH: building meter far above its baseline for 30+ minutes."""
    baseline = pd.read_parquet(PROCESSED / "baseline_energy.parquet")
    scored = score(bl.energy_readings(), baseline, "kWh")
    excess = scored["value"] - scored["expected"]
    flagged = scored[(scored["z"] > d.Z_LIMIT) & (excess > d.ENERGY_MIN_EXCESS_KWH)]
    alerts = []
    for ep in d.group_into_episodes(flagged):
        if len(ep) < d.ENERGY_MIN_READINGS:
            continue
        extra_kwh = float((ep["value"] - ep["expected"]).sum())
        cost, co2 = electricity_cost(extra_kwh)
        worst = ep.loc[ep["z"].idxmax()]
        alerts.append(
            make_alert(
                "ENERGY-HIGH",
                ep,
                "medium",
                f"{bl.METERS[worst.sensor_id]} used {extra_kwh:.1f} kWh more than normal "
                f"({len(ep) * 15} min, worst {worst.value:.1f} vs {worst.expected:.1f} kWh)",
                worst_value=float(worst.value),
                expected_value=float(worst.expected),
                extra_kwh=round(extra_kwh, 1),
                extra_cost_gbp=cost,
                extra_co2_kg=co2,
            )
        )
    return alerts


def temperature_alerts():
    """Rule TEMP-HIGH: room much warmer than its neighbours (compared with normal) for 1+ hour."""
    temps = d.add_neighbour_difference(bl.temperature_readings())
    baseline = bl.build_baseline(
        temps
    )  # baseline of the DIFFERENCE, not the raw temperature
    baseline.to_parquet(PROCESSED / "baseline_temp_vs_neighbours.parquet", index=False)
    scored = score(temps, baseline, "ZoneTemp")
    excess = scored["value"] - scored["expected"]
    flagged = scored[(scored["z"] > d.Z_LIMIT) & (excess > d.TEMP_MIN_EXCESS_C)]
    alerts = []
    for ep in d.group_into_episodes(flagged):
        if len(ep) < d.TEMP_MIN_READINGS:
            continue
        ep = ep.assign(excess=ep["value"] - ep["expected"])
        night = ep[ep["timestamp"].dt.hour < 5]
        heating = ep[ep["timestamp"].dt.month.isin(d.HEATING_MONTHS)]
        gas_kwh, cost, co2 = heating_waste(
            ep.iloc[0].room_id, float(heating["excess"].sum() * 0.25)
        )
        hours = (ep["timestamp"].max() - ep["timestamp"].min()).total_seconds() / 3600
        alerts.append(
            make_alert(
                "TEMP-HIGH",
                ep,
                "high" if hours > 24 else "medium",
                f"{ep.iloc[0].room_id} was on average {ep['excess'].mean():.1f} C warmer than "
                f"usual compared with its neighbours, for {hours:.0f} hours"
                + (
                    f", including {len(night) / 4:.0f} hours at night"
                    if len(night)
                    else ""
                ),
                worst_value=float(ep["raw_value"].max()),
                expected_value=float(
                    (ep["raw_value"] - ep["excess"]).loc[ep["raw_value"].idxmax()]
                ),
                extra_kwh=gas_kwh,
                extra_cost_gbp=cost,
                extra_co2_kg=co2,
            )
        )
    return alerts, temps


def drift_alerts(temps):
    """Rule DRIFT: a room's weekly average, relative to neighbours, keeps rising."""
    weekly = (
        temps.set_index("timestamp")
        .groupby(["sensor_id", "room_id", "building_id"])["value"]
        .resample("W-MON", label="left", closed="left")
        .mean()
        .reset_index()
    )
    alerts = []
    for sensor_id, room in weekly.groupby("sensor_id"):
        room = room.reset_index(drop=True)
        # slope over 3 weeks: (this week - week before last) / 2
        room["slope"] = (room["value"] - room["value"].shift(2)) / 2
        rising = room[room["slope"] > d.DRIFT_C_PER_WEEK]
        for ep in d.group_into_episodes(rising, max_gap_minutes=7 * 24 * 60):
            alerts.append(
                make_alert(
                    "DRIFT",
                    ep,
                    "low",
                    f"{ep.iloc[0].room_id} warmed by {ep['slope'].max():.1f} C per week "
                    f"relative to its neighbours (leading indicator of a fault)",
                    worst_value=float(ep["value"].max()),
                )
            )
    return alerts


def flatline_alerts():
    """Rule FLATLINE: exactly the same value too many times in a row."""
    alerts = []
    for measure in ["CO2", "ZoneTemp", "kWh"]:
        readings = bl.load_readings([measure])
        readings = readings[
            readings["sensor_id"] != "PV_ROOF_GEN_kWh"
        ]  # 0 at night is real
        stuck = d.flatline_runs(readings, measure)
        # a gap in the data (outage, missing reading) does not mean the sensor got better
        for ep in d.group_into_episodes(stuck, max_gap_minutes=3 * 24 * 60):
            days = (
                ep["timestamp"].max() - ep["timestamp"].min()
            ).total_seconds() / 86400
            alerts.append(
                make_alert(
                    "FLATLINE",
                    ep,
                    "high" if days > 1 else "medium",
                    f"{ep.iloc[0].sensor_id} sent exactly {ep.iloc[0].value:g} "
                    f"{len(ep):,} times in a row ({days:.1f} days): sensor probably frozen",
                    worst_value=float(ep.iloc[0].value),
                )
            )
    return alerts


def silent_alerts():
    """Rule SILENT: a whole building sent nothing for 2+ hours."""
    readings = bl.load_readings(["ZoneTemp", "kWh"])
    alerts = []
    for building_id, rows in readings.groupby("building_id"):
        times = (
            pd.Series(rows["timestamp"].unique()).sort_values().reset_index(drop=True)
        )
        gaps = times.diff()
        for i in gaps[gaps > pd.Timedelta(hours=d.SILENT_HOURS)].index:
            ep = pd.DataFrame(
                {"timestamp": [times[i - 1], times[i]], "building_id": building_id}
            )
            alerts.append(
                make_alert(
                    "SILENT",
                    ep,
                    "high",
                    f"{building_id}: no data at all for {gaps[i].total_seconds() / 3600:.1f} hours "
                    f"(network or BMS outage, not broken sensors)",
                )
            )
    return alerts


if __name__ == "__main__":
    start = datetime.now()
    alerts = energy_alerts()
    temp_alerts, temps = temperature_alerts()
    alerts += temp_alerts + drift_alerts(temps) + flatline_alerts() + silent_alerts()

    engine = bl.create_engine(bl.DATABASE_URL)
    SQLModel.metadata.create_all(engine, tables=[Alert.__table__])
    with Session(engine, expire_on_commit=False) as session:
        session.exec(
            delete(Alert).where(Alert.source == "history")
        )  # re-runs start clean
        session.add_all(alerts)
        session.commit()

    table = pd.DataFrame([a.model_dump() for a in alerts])
    print(f"{len(alerts)} alerts from six months of history:\n")
    print(table.groupby("rule").size().to_string(), "\n")
    for a in alerts:
        print(f"  {a.rule:12} {a.started:%d %b %H:%M}  {a.message}")

    found_1 = any(
        a.room_id == "B2-202" and a.rule == "TEMP-HIGH" and a.started.month == 3
        for a in alerts
    )
    found_2 = any(
        a.sensor_id == "BLKB_GF_SCI_LAB_CO2" and a.rule == "FLATLINE" for a in alerts
    )
    print(
        f"\nHidden fault 1 (Library valve stuck):   {'FOUND' if found_1 else 'MISSED'}"
    )
    print(
        f"Hidden fault 2 (Science Lab CO2 frozen): {'FOUND' if found_2 else 'MISSED'}"
    )
    print(f"Finished in {(datetime.now() - start).seconds} s")
