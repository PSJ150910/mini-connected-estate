# Learning journal

## Module 4: Classroom temperature study

**Dates:** 27 to 30 Nov 2026, finished 11 Dec 2026
**Goal:** answer the head teacher's question "Are our classrooms comfortable?" using six months of sensor data, and publish the answer as a proper report.
**Result:** done. 5 findings, 5 charts, `src/study.py`, and a Quarto report (`reports/temperature_study.pdf` and `.html`).

---

### 1. The story of this module

Every room has a thermometer and a people counter that write a number every 15 minutes. Six months of that is 262,661 temperature readings. In this module I read them like a data analyst: explore, ask questions, count, draw charts, and write a report a non-technical person can read.

**Comfort band used:** above **24°C** = too warm, below **19°C** = too cold. **Lesson time** = 09:00 to 16:00. **School days** = Monday to Friday, not a holiday (87 days).

---

### 2. Concepts I learned

#### EDA (Exploratory Data Analysis)
- Looking at data before deciding anything: how many rows, what columns, min/max, gaps, odd values.
- Done in **Jupyter notebooks**: code in small "cells", the result shows under each cell. Good for exploring; not good for final code.

#### Getting data through the API, not the database
- `GET /rooms` and `GET /rooms/{id}/readings?measure=ZoneTemp` (added to `src/api.py`).
- Why: other teams and apps only see the API. If the database changes, the API stays the same.
- `httpx` = the Python library that calls web addresses. `raise_for_status()` stops loudly on a 404/500.
- Saved a **snapshot** (`data/processed/room_study.parquet`) so I don't need the API running every time. **Parquet** = a fast, compressed table file. It stays out of Git (`data/processed/` is in `.gitignore`), because data can be rebuilt.

#### pandas tools I used
| Tool | What it does | Example |
|---|---|---|
| `merge` | join two tables on matching columns | temperature + people for the same room and time |
| `groupby(...).agg(...)` | split into groups, calculate one number per group | hottest reading per room per day |
| `resample("1h")` | change the time step (15 min -> 1 hour) | hourly average temperature |
| `.dt.hour`, `.dt.day_name()` | pull parts out of a timestamp | hour of day, weekday |
| boolean filter | keep rows where a condition is true | `school[school["hour"] == 8]` |

#### A "room-day"
- One room on one school day. 15 rooms x 87 days ~ 1,300 room-days. A room-day "overheated" if any lesson-time reading was above 24°C.
- **Strict version:** above 24°C for more than one reading gives 67.2% instead of 74.8%. Giving both numbers shows how sure we are.

#### Plotly charts
- `plotly.express` makes interactive charts in one line (`px.bar`, `px.line`). `template="simple_white"` gives one clean look.
- A good chart title **says the finding** ("Overheating peaks at 14:00"), not just the topic ("Temperature by hour").
- PNG export needs `kaleido`, which needs Chrome libraries on Linux (we installed them in WSL).

#### From notebook to reusable code (refactoring)
- Final calculations moved into `src/study.py`: one function per question, one per chart. The report imports them, so the numbers are made one way only.

#### Quarto reports
- One text file (`.qmd`) = Markdown text + pictures + settings at the top (the "YAML header"). `quarto render` turns it into **PDF and HTML**.
- `<!-- ... -->` is a hidden note. A line starting with 4+ spaces shows as code, so text must start at the left edge.

#### Thermal mass
- Walls and floors store heat. After a weekend with the heating off they are cold, so Monday's heating must warm the building itself first. That is why Monday mornings are ~1.5 hours behind.

---

### 3. Results

| Question | Answer |
|---|---|
| When are rooms too warm? | Peak at **14:00: 65%** of rooms above 24°C. Starts 10:00, dip at 12:00 (lunch), gone by 17:00 |
| How many school days overheat? | **74.8%** of room-days (strict: 67.2%). March 20%, April 61%, May to July ~100% |
| Which room is worst? | **Library 89.4%** (stuck heating valve in March, hidden fault 1). Best: **Canteen 58.6%** (only full at lunch) |
| Cold Monday mornings? | **80%** of Monday arrival hours below 19°C, **0%** on other days |
| Heated while empty? | **Canteen ~470 hours** (78% of lesson time). Other rooms ~130 hours (lunch + 15:30-16:00), which is normal |

**Recommendations in the report:** shading and ventilation for summer afternoons; optimum start on Mondays; a separate Canteen heating zone; fix the Library valve and alert on night-time heat (Module 5).

---

### 4. What broke and how I fixed it

| Problem | Cause | Fix | Lesson |
|---|---|---|---|
| Stray empty `docker-compose.ym` file | Typo in a file name earlier | Deleted it | Check file names; an empty file can confuse tools |
| Chart PNG export failed | kaleido needs Chrome libraries that WSL Ubuntu didn't have | Installed the missing libraries | Linux installs only the minimum; read the error for the missing library name |
| My report text showed as grey code | Lines started with 5 spaces | Text starts at the left edge | In Markdown, 4+ spaces = code block |
| Report didn't change after editing | Quarto only builds when asked | Run `quarto render` again, reopen the PDF | The output file is a copy, not live |

---

### 5. Command cheat sheet

```
cd ~/projects/mini-connected-estate
uv add httpx plotly pyarrow ipykernel nbformat kaleido
uv run python -m uvicorn api:app --app-dir src --reload   # API for the notebooks
uv run python src/study.py                                 # makes the 5 charts in reports/figures/
quarto render reports/temperature_study.qmd               # makes the PDF + HTML
explorer.exe reports                                       # open the folder in Windows
```
Browser: http://127.0.0.1:8000/rooms and http://127.0.0.1:8000/rooms/B1-101/readings?measure=Occ&start=2026-06-01&end=2026-06-08
