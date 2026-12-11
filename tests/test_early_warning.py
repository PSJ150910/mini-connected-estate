"""Module 5 tests: small, fast checks that the detection rules do what they say.

Run with:  uv run python -m pytest -v tests/test_early_warning.py
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import detectors as d
from baselines import day_kind, robust_spread
from energy_factors import electricity_cost, heating_waste


def readings(values, sensor="S1", start="2026-06-02 20:00"):
    times = pd.date_range(start, periods=len(values), freq="15min", tz="UTC")
    return pd.DataFrame({"sensor_id": sensor, "timestamp": times, "value": values})


def test_day_kind_school_day_weekend_and_holiday():
    kinds = day_kind(
        pd.to_datetime(["2026-06-02 10:00", "2026-06-06 10:00", "2026-04-01 10:00"])
    )
    assert list(kinds) == [
        "Tuesday",
        "Closed",
        "Closed",
    ]  # Tue, Saturday, Easter holiday


def test_robust_spread_ignores_one_crazy_value():
    normal = pd.Series([10.0, 10.2, 9.8, 10.1, 9.9])
    with_spike = pd.Series([10.0, 10.2, 9.8, 10.1, 999.0])
    assert robust_spread(with_spike) == pytest.approx(robust_spread(normal), abs=0.2)


def test_z_score_uses_minimum_spread():
    z = d.z_score(pd.Series([8.0]), pd.Series([6.0]), pd.Series([0.0]), "kWh")
    assert z.iloc[0] == pytest.approx(2 / 0.3)  # spread 0 would divide by zero


def test_flatline_finds_frozen_sensor_but_not_noisy_one():
    frozen = readings([612.0] * 10, "CO2_FROZEN")
    noisy = readings([420, 431, 418, 425, 440, 422, 419, 433, 427, 421], "CO2_OK")
    stuck = d.flatline_runs(pd.concat([frozen, noisy]), "CO2")
    assert set(stuck["sensor_id"]) == {"CO2_FROZEN"}


def test_episodes_join_close_readings_and_split_far_ones():
    flagged = readings([1, 1, 1])
    later = readings([1, 1], start="2026-06-03 09:00")
    episodes = d.group_into_episodes(pd.concat([flagged, later]))
    assert [len(e) for e in episodes] == [3, 2]


def test_neighbour_difference_cancels_the_weather():
    temps = pd.DataFrame(
        {
            "building_id": "B2",
            "timestamp": pd.Timestamp("2026-07-01 12:00", tz="UTC"),
            "sensor_id": ["A", "B", "C"],
            "value": [26.0, 26.2, 31.0],  # hot day, C is broken
        }
    )
    diff = d.add_neighbour_difference(temps).set_index("sensor_id")["value"]
    assert diff["A"] == pytest.approx(-0.2) and diff["C"] == pytest.approx(4.8)


def test_cost_and_carbon():
    assert electricity_cost(100) == (25.0, 17.7)  # 100 kWh x £0.25 and x 0.177 kg
    gas_kwh, cost, _ = heating_waste("B1-101", 90)  # 90 degree-hours x 0.15 kW / 0.9
    assert cost == pytest.approx(1.05)
    assert gas_kwh == pytest.approx(15.0)
