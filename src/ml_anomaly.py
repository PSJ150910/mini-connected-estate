"""Module 5, Lesson 2b: a MACHINE LEARNING second opinion (Isolation Forest).

Our rules (z-score, flatline...) need a human to say what "unusual" means.
An Isolation Forest learns it from the data by itself:

  It builds many random "trees" that keep cutting the data in two at random places.
  A normal reading sits in a crowd, so it takes MANY cuts to isolate it.
  An odd reading sits alone, so it gets isolated in just a FEW cuts.
  Few cuts = high anomaly score.

We give it, for every room and every 15 minutes:
  - temperature minus the neighbours' temperature
  - CO2, and how FULL the room is (people / most people ever seen in that room)
    (our first try used the raw people count, and the model just flagged the Main Hall
     every day, because 120 people is "rare" compared with 30-seat classrooms.
     Lesson: give the model numbers that are fair to compare across rooms.)
  - time of day (as a circle, so 23:45 is next to 00:00) and whether school is open

Run with:  uv run python src/ml_anomaly.py   (after src/detect_history.py)
Then it compares its findings with the rules.
"""

import numpy as np
from sklearn.ensemble import IsolationForest

import baselines as bl
import detectors as d

FEATURES = [
    "temp_vs_neighbours",
    "co2",
    "fullness",
    "time_sin",
    "time_cos",
    "school_open",
]


def build_table():
    readings = bl.load_readings(["ZoneTemp", "CO2", "Occ"])
    wide = (
        readings.pivot_table(
            index=["room_id", "building_id", "timestamp", "day_kind"],
            columns="measure",
            values="value",
        )
        .reset_index()
        .dropna()
    )
    wide = wide.rename(columns={"ZoneTemp": "temp", "CO2": "co2", "Occ": "people"})
    wide["fullness"] = wide["people"] / wide.groupby("room_id")["people"].transform(
        "max"
    )
    middle = wide.groupby(["building_id", "timestamp"])["temp"].transform("median")
    wide["temp_vs_neighbours"] = wide["temp"] - middle
    minutes = wide["timestamp"].dt.hour * 60 + wide["timestamp"].dt.minute
    wide["time_sin"] = np.sin(2 * np.pi * minutes / 1440)
    wide["time_cos"] = np.cos(2 * np.pi * minutes / 1440)
    wide["school_open"] = (wide["day_kind"] != "Closed").astype(int)
    return wide


if __name__ == "__main__":
    table = build_table()
    # contamination = what share of the data we EXPECT to be odd. We guess 1%.
    model = IsolationForest(n_estimators=200, contamination=0.01, random_state=42)
    table["odd"] = model.fit_predict(table[FEATURES]) == -1  # -1 means "anomaly"
    table["score"] = -model.score_samples(table[FEATURES])  # higher = stranger

    odd = table[table["odd"]]
    print(
        f"Isolation Forest flagged {len(odd):,} of {len(table):,} readings (1%, as we told it)\n"
    )
    print("Where are they?")
    print(
        odd.groupby("room_id").size().sort_values(ascending=False).head(6).to_string(),
        "\n",
    )

    library_fault = table[
        (table["room_id"] == "B2-202")
        & table["timestamp"].between("2026-03-09", "2026-03-30")
    ]
    print(
        f"Library during the stuck valve (9-29 March): {library_fault['odd'].mean():.0%} flagged"
    )
    lab = table[
        (table["room_id"] == "B2-201") & (table["timestamp"] >= "2026-05-12 10:00")
    ]
    print(
        f"Science Lab with the frozen CO2 sensor:      {lab['odd'].mean():.0%} flagged"
    )

    # Turn long runs of odd readings into episodes, like the rules do
    odd = odd.assign(sensor_id=odd["room_id"])
    episodes = [ep for ep in d.group_into_episodes(odd) if len(ep) >= 8]
    in_fault = sum(
        ep.iloc[0].room_id == "B2-202" and ep["timestamp"].min().month == 3
        for ep in episodes
    )
    print(
        f"\nEpisodes of 2+ hours: {len(episodes)} ({in_fault} of them are the Library fault)"
    )
    for ep in episodes[:10]:
        print(
            f"  {ep.iloc[0].room_id}  {ep['timestamp'].min():%d %b %H:%M} for "
            f"{len(ep) / 4:.0f} h  (temp vs neighbours {ep['temp_vs_neighbours'].mean():+.1f} C)"
        )
    print(
        "\nLesson: the model finds the Library fault on its own, with no rule written for it,"
    )
    print(
        "but it cannot see a FROZEN sensor (612 ppm is a perfectly normal-looking number)."
    )
    print("That is why real systems use rules AND machine learning together.")
