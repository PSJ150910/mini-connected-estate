"""Module 4: the classroom temperature study, as reusable code.

The notebooks were for exploring. This file keeps the FINAL version of each
calculation and chart, so the report (and anyone else) can reuse them.

Try it:   uv run python src/study.py      (saves 5 charts to reports/figures/)
"""

from pathlib import Path

import pandas as pd
import plotly.express as px

ROOT = Path(__file__).resolve().parent.parent  # the project folder, wherever we run from
DATA = ROOT / "data" / "processed" / "room_study.parquet"

TOO_WARM = 24  # °C, study threshold
TOO_COLD = 19  # °C, study threshold
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
HOLIDAYS = [
    ("2026-03-30", "2026-04-10"),  # Easter
    ("2026-05-25", "2026-05-29"),  # Half term
    ("2026-07-22", "2026-08-31"),  # Summer
]
BLUE, RED, GREY = "#2563eb", "#dc2626", "#9ca3af"
px.defaults.template = "simple_white"  # one clean look for every chart
# (this template draws reference lines invisible by default, so we give them line_width=2, opacity=1)


# ---------------------------------------------------------------
# 1. DATA
# ---------------------------------------------------------------
def load_school_days():
    """Every reading on a school day (Mon-Fri, not a holiday), with handy extra columns."""
    study = pd.read_parquet(DATA)
    study["date"] = study["timestamp"].dt.tz_localize(None).dt.normalize()
    study["is_holiday"] = False
    for start, end in HOLIDAYS:
        study.loc[study["date"].between(start, end), "is_holiday"] = True
    school = study[(study["timestamp"].dt.day_of_week < 5) & ~study["is_holiday"]].copy()
    school["hour"] = school["timestamp"].dt.hour
    school["time"] = school["timestamp"].dt.strftime("%H:%M")
    school["weekday"] = school["timestamp"].dt.day_name()
    school["month"] = school["timestamp"].dt.month_name()
    return school


def lesson_time(school):
    """Only 09:00 to 16:00, when students are in lessons."""
    return school[(school["hour"] >= 9) & (school["hour"] < 16)]


# ---------------------------------------------------------------
# 2. NUMBERS (one function per research question)
# ---------------------------------------------------------------
def share_too_warm_by_hour(school):
    """Q1: % of room-hours above 24 °C, for each hour of the day."""
    hourly = (
        school.set_index("timestamp").groupby("room_id")["temp"]
        .resample("1h").mean().dropna().reset_index()
    )
    hourly["hour"] = hourly["timestamp"].dt.hour
    return (hourly.assign(too_warm=hourly["temp"] > TOO_WARM)
            .groupby("hour")["too_warm"].mean().mul(100).round(1).reset_index(name="pct"))


def room_days(school):
    """Q2: one row per room per school day, with the hottest lesson-time reading."""
    days = (
        lesson_time(school).groupby(["room_id", "name", "date", "month"])
        .agg(max_temp=("temp", "max")).reset_index()
    )
    days["overheated"] = days["max_temp"] > TOO_WARM
    return days


def arrival_mornings(school):
    """Q3: one row per room per morning, coldest reading 08:00-09:00 (students arrive)."""
    mornings = (
        school[school["hour"] == 8].groupby(["room_id", "date", "weekday", "month"])
        .agg(coldest=("temp", "min")).reset_index()
    )
    mornings["cold"] = mornings["coldest"] < TOO_COLD
    return mornings


def empty_but_heated(school):
    """Q4: per room, lesson-time hours with nobody in but the room kept at 19 °C or more."""
    lessons = lesson_time(school)
    total = lessons.groupby(["room_id", "name"]).size() / 4
    empty = lessons[lessons["people"] == 0]
    heated = empty[empty["temp"] >= TOO_COLD].groupby(["room_id", "name"]).size() / 4
    table = pd.DataFrame({"lesson_hours": total, "empty_heated_hours": heated}).fillna(0)
    table["pct_of_lesson_time"] = (table["empty_heated_hours"] / table["lesson_hours"] * 100).round(1)
    return table.reset_index().sort_values("empty_heated_hours", ascending=False)


# ---------------------------------------------------------------
# 3. CHARTS (each returns a Plotly figure)
# ---------------------------------------------------------------
def chart_warm_by_hour(school):
    data = share_too_warm_by_hour(school)
    data = data[(data["hour"] >= 7) & (data["hour"] <= 17)]
    fig = px.bar(data, x="hour", y="pct", color_discrete_sequence=[RED],
                 labels={"hour": "Hour of day (UTC)", "pct": "% of room-hours above 24°C"},
                 title="Overheating peaks at 14:00, when 2 in 3 rooms are above 24°C")
    fig.update_xaxes(dtick=1)
    return fig


def chart_overheating_by_month(school):
    data = (room_days(school).groupby("month", sort=False)["overheated"]
            .mean().mul(100).round(1).reset_index(name="pct"))
    fig = px.bar(data, x="month", y="pct", text="pct", color_discrete_sequence=[RED],
                 labels={"month": "", "pct": "% of room-days above 24°C"},
                 title="From May, almost every room overheats every school day")
    fig.update_traces(texttemplate="%{text:.0f}%", textposition="outside")
    fig.update_yaxes(range=[0, 110])
    return fig


def chart_overheating_by_room(school):
    data = (room_days(school).groupby("name")["overheated"]
            .mean().mul(100).round(1).reset_index(name="pct"))
    fig = px.bar(data, x="pct", y="name", orientation="h", color_discrete_sequence=[RED],
                 labels={"pct": "% of school days above 24°C", "name": ""},
                 title="The Library overheats most, the Canteen least")
    fig.update_yaxes(categoryorder="total ascending")
    return fig


def chart_monday_vs_friday(school):
    early = school[school["weekday"].isin(["Monday", "Friday"])
                   & (school["time"] >= "06:00") & (school["time"] < "11:00")]
    curve = early.groupby(["time", "weekday"])["temp"].mean().reset_index()
    fig = px.line(curve, x="time", y="temp", color="weekday",
                  color_discrete_map={"Monday": BLUE, "Friday": GREY},
                  labels={"time": "Time of day (UTC)", "temp": "Average room temperature (°C)",
                          "weekday": ""},
                  title="Monday mornings are about 1.5 hours behind Fridays")
    fig.add_hline(y=TOO_COLD, line_dash="dash", line_color=BLUE, line_width=2, opacity=1,
                  annotation_text="19°C", annotation_position="bottom right")
    fig.add_vline(x="08:45", line_dash="dot", line_color="black", line_width=2, opacity=1)
    fig.add_annotation(x="08:45", y=1, yref="paper", text="first lesson",
                       showarrow=False, yanchor="bottom")
    return fig


def chart_empty_but_heated(school):
    data = empty_but_heated(school)
    fig = px.bar(data, x="empty_heated_hours", y="name", orientation="h",
                 color_discrete_sequence=[GREY],
                 labels={"empty_heated_hours": "Lesson-time hours empty but at 19°C or more",
                         "name": ""},
                 title="The Canteen is heated while empty for ~470 hours")
    fig.update_yaxes(categoryorder="total ascending")
    return fig


CHARTS = {
    "1_warm_by_hour": chart_warm_by_hour,
    "2_overheating_by_month": chart_overheating_by_month,
    "3_overheating_by_room": chart_overheating_by_room,
    "4_monday_vs_friday": chart_monday_vs_friday,
    "5_empty_but_heated": chart_empty_but_heated,
}


if __name__ == "__main__":
    school = load_school_days()
    out = ROOT / "reports" / "figures"
    out.mkdir(parents=True, exist_ok=True)
    for name, make_chart in CHARTS.items():
        make_chart(school).write_image(out / f"{name}.png", width=900, height=500, scale=2)
        print("Saved", out / f"{name}.png")