# Learning journal

## Module 5: Early warning and root cause

**Date:** 11 Dec 2026
**Goal:** spot problems before anyone complains, and in one click show the asset, its repair history and its manual together.
**Result:** done. Both hidden faults from Module 1 are flagged, an injected live fault raises an alert in **2 seconds**, and `/alerts/{id}/context` explains each alert. Automatic check: **10 of 10 pass**, on SQLite and on PostgreSQL + TimescaleDB. 21 unit tests pass.

---

### 1. The story of this module

In Module 4 we looked back at six months of data and found problems weeks after they happened. A real facilities team wants the opposite: **the twin taps them on the shoulder the moment something looks wrong**, and tells them where to look.

The Library is the perfect example. Its heating valve stuck open on **9 March**. The twin's rules flag it from the very first hour. The first person to complain did so on **11 March** (job WO-26013, "Too hot, radiators won't turn off"). That job was **cancelled**, so was the next one on 17 March, and the valve was only fixed on **24 March**. That is 15 days of wasted gas and an uncomfortable library that early warning would have avoided.

The module has five pieces:

```
history ─► 1. BASELINE (what is normal?) ─► 2. RULES + ML (is this unusual?) ─► alert table
live BMS ─► 3. MQTT broker ─► subscriber runs the SAME rules ─────────────────► alert table
alert ─► 4. ROOT CAUSE (suspects, evidence, jobs, manuals) ─► 5. COST (kWh, £, CO2)
```

---

### 2. Concepts I learned

#### Baseline = what "normal" looks like
- For every meter and room, for every **type of day** (Monday ... Friday, or "Closed") and every **15-minute slot**, we store:
  - **expected** = the **median** reading (the middle value; a few crazy readings can't move it)
  - **spread** = the normal wobble around it (robust standard deviation, explained below)
- Example (Block A electricity, kWh per 15 min): Tuesday 03:00 = **6.05** (empty), Tuesday 10:00 = **23.01** (lessons), Friday 15:15 = **21.80**, Friday 15:30 = **5.82** (school's out), Closed 10:00 = **6.07**.
- **Why "Closed" instead of the weekday?** A holiday Monday looks exactly like a Sunday: an empty school. So weekends and holidays share one baseline.
- **Why 15-minute slots and not hours?** Our first try used whole hours, and **every Friday at 15:00 looked like a fault** (16 false alerts!). Lessons end at 15:30, so the 15:00 hour is half full, half empty, and its median fell in the gap between the two. Lesson: a baseline must follow how the building really works (the school bell), not round numbers.

#### Robust statistics (median and MAD)
- The normal average and standard deviation are pulled up by the very faults we want to find.
- **MAD** = median of the distances from the median. **Robust spread = 1.4826 × MAD** (1.4826 makes it match a normal standard deviation on clean data).
- Test: `[10, 10.2, 9.8, 10.1, 999]` has nearly the same robust spread as the same list without 999.

#### z-score = how unusual is this reading?
- `z = (reading − expected) / spread`. Example: expected 6 kWh, spread 0.4, reading 8 → z = 5.
- We alert when **z > 4** AND the excess is big enough to matter (1 kWh, or 2°C) AND it lasts (2 readings for energy, 4 for temperature). One odd reading is noise; several in a row is a problem.
- Never divide by a tiny spread: we use at least 0.3.

#### Compare with the neighbours (cancel the weather)
- In July every room is warm because of the weather. So for temperature we use **room temperature − the median temperature of its building at the same moment**, and build the baseline on that difference.
- The Library was **+4.9°C** compared with its neighbours, day and night, for 21 days. No other room ever triggered.

#### The five rules (`src/detectors.py`)
| Rule | In one sentence | Found in history |
|---|---|---|
| ENERGY-HIGH | Building uses much more electricity than normal for this day and time | 0 (correct: no planted energy fault) |
| TEMP-HIGH | Room much warmer than its neighbours, compared with normal | Library, 9 to 29 March (**hidden fault 1**) |
| FLATLINE | Sensor sends exactly the same number too many times | Science Lab CO2 = 612, 10,465 times (**hidden fault 2**) |
| SILENT | No data at all from a building | Block B, 48.2 hours in June (the network outage from Module 3) |
| DRIFT | A room keeps getting warmer week after week | Library, +2.5°C per week at the start of the fault |

- **Drift is a leading indicator:** a slow rise is a warning before the room becomes really uncomfortable.
- **Episodes:** 100 unusual readings in a row are one problem, not 100 alerts, so we group them.
- Module 3 said "the real fix for Block B is an alert when a building goes quiet". That's rule SILENT.

#### Machine learning: Isolation Forest (`src/ml_anomaly.py`)
- Builds many random trees that keep cutting the data in two at random. A normal reading sits in a crowd and needs many cuts to be isolated; an odd one is isolated in a few. Few cuts = strange.
- **contamination = 0.01** means "I expect 1% of the data to be odd". The model ALWAYS flags that share, even on perfect data, so you must check what it flags.
- **First try:** it flagged the Main Hall every day, because 120 people is "rare" next to 30-seat classrooms. **Fix:** use **fullness** (people ÷ most people ever seen in that room). Give the model numbers that are fair to compare.
- **Result:** 22 of its 23 long episodes are the Library fault, found with no rule written for it. But it saw **0%** of the frozen CO2 sensor, because 612 ppm is a perfectly normal-looking number.
- **Lesson:** real systems use **rules AND machine learning together**. Rules catch what you know to look for; ML catches surprises.

#### Streaming data with MQTT
- **Broker** (Mosquitto, in Docker) = the post office. **Publisher** = sends messages to a **topic** (an address, e.g. `campus/B1/MTR_BLKA_ELEC_kWh`). **Subscriber** = asks for `campus/+/#` and gets every message within milliseconds. They never talk directly.
- Wildcards: `+` = exactly one level (any building), `#` = everything below.
- **QoS** (quality of service): 0 = fire and forget, **1 = at least once** (the broker confirms; we use this), 2 = exactly once (slowest).
- Topics should not contain spaces, so Block C's messy point names get `_` instead.
- Port **1883** = normal MQTT. On a real network you add passwords and TLS on port 8883; `allow_anonymous true` is for a laptop only.
- `src/live_publisher.py` pretends to be the BMS: it replays our history, one 15-minute step every 2 seconds (a school day in ~3 minutes).
- `src/live_subscriber.py` stores each reading (table `livereading`), and when a building's whole step has arrived it runs the **same rules with the same baselines** as the history job. A **watchdog thread** checks every 5 seconds whether a building has gone quiet (30 s = offline).
- **Threads and a lock:** the MQTT thread and the watchdog thread share the same memory, so a `Lock` makes them take turns.

#### Chaos testing: break it on purpose (`src/inject_fault.py`)
- The publisher also listens on `campus/control/fault`. Faults: `ahu-left-on`, `room-overheat`, `sensor-freeze`, `building-offline`, `clear`.
- You only trust an alarm you have seen go off.
- **Interesting result:** the AHU fault was caught at night in 2 s, but during lessons the extra 4 kWh hides inside the normal busy-day wobble, so the alert "goes back to normal" at 08:45. Faults are easiest to see when the building should be quiet. That's why energy managers look at night and weekend use first.

#### Root cause analysis (`src/root_cause.py`)
For each alert the twin builds:
1. **Suspects**, using the **Brick model from Module 2** (SPARQL query: which AHU feeds this room, which rooms share it) and the asset register (which boiler heats the building).
2. **Evidence for and against.** For the Library:
   - Library averaged 23.0°C, the other 4 rooms on AHU-03 averaged 18.0°C → **only this room**, so shared plant (AHU-03, boiler BLR-02) is probably fine.
   - It stayed at 20.8°C between 00:00 and 05:00, when the heating is off → **heat is still getting in**.
   - Conclusion: **radiator valve stuck open** (high), boiler (low), AHU (low). The valve isn't in our asset register, which is a real-world gap.
3. **Repair history**, ranked: jobs raised **during the alert with the same symptom** first (keyword match: "hot", "radiator"...), then jobs on the likely suspects, then the rest.
4. **Manuals and certificates** through the one-ID links from Module 2. Missing manuals are reported, e.g. **no O&M manual for boiler BLR-02**, a handover gap for Module 7.

For the injected AHU fault: top suspect **AHU-01** ("fan was ON during the extra use"), manual **O&M_AHU_1_2.pdf**, and AHU-01's 10 latest jobs.

#### Energy, cost and carbon (`src/energy_factors.py`)
- **Electricity:** extra kWh = sum of (reading − expected). × **£0.25/kWh** and × **0.177 kg CO2e/kWh**.
- **Heating (gas):** extra gas = degree-hours too warm × the room's heat loss (kW per °C) ÷ boiler efficiency (0.9). × **£0.07/kWh** and × **0.183 kg CO2e/kWh**. Counted only in heating months.
- Library fault: **687 kWh of gas ≈ £48 and 126 kg CO2e**. Small for one room, but an estate has hundreds of rooms and this ran for 3 weeks.
- These are **assumptions** kept in one file. Carbon factors come from the UK government conversion factors (published every June). A real energy manager uses the school's own tariff.

#### PostgreSQL + TimescaleDB
- Everything also runs on the Docker database: set `DATABASE_URL` and the same scripts work. The subscriber turns `livereading` into a **hypertable** (TimescaleDB splits it into time chunks). A hypertable's key must include the time column, so the key is (sensor_id, received_at).
- Bug found: the publisher's SQL used `:start` placeholders as a plain string. SQLite accepted it, PostgreSQL's driver didn't. Fix: wrap the SQL in `text()`, which works on both. **Always test on the real database too.**

---

### 3. New API endpoints

| Address | What it gives |
|---|---|
| `GET /alerts?status=open&rule=TEMP-HIGH&source=live` | Alerts, newest first |
| `GET /alerts/summary` | Open alerts per rule + total extra kWh, £ and CO2 |
| `GET /alerts/{id}` | One alert |
| `GET /alerts/{id}/context` | **One click from alert to root cause:** where, suspects, evidence, work orders, manuals, documents, cost |
| `POST /alerts/{id}/close?note=...` | A person marks it dealt with (the computer flags, a human decides) |
| `GET /documents/{file}` | Opens the PDF manual or certificate in the browser (blocks `../` tricks) |

---

### 4. What broke and how we fixed it

| Problem | Cause | Fix | Lesson |
|---|---|---|---|
| 16 "energy" alerts, every Friday at 15:00 | Hourly baseline mixed the full 15:00-15:30 with the empty 15:30-16:00 | 15-minute slots | Follow the building's real rhythm |
| Isolation Forest flagged the Main Hall every day | Raw people count, 120 vs 30 | Use fullness (people ÷ room maximum) | Make features fair to compare |
| Frozen CO2 split into 3 alerts | The June outage and missing readings broke the run | Join flatline episodes across gaps of up to 3 days | A gap in data doesn't mean the sensor got better |
| `Datetime values must have timezone information` | The database stores UTC times; my code passed times without a zone | `as_utc()` helper | Keep every time in UTC with the zone attached |
| Alerts empty after saving | SQLModel "expires" objects after commit | `Session(expire_on_commit=False)` | Know what the database library does behind your back |
| Live test failed on PostgreSQL only | `:start` placeholders in a plain SQL string | `text()` | Test on every database you support |

---

### 5. Command cheat sheet

```
cd ~/projects/mini-connected-estate
git pull                                   # get Module 5
uv sync                                    # installs scikit-learn, paho-mqtt
uv run python src/rebuild.py               # rebuilds everything, now with baselines + history alerts
uv run python src/ml_anomaly.py            # Isolation Forest second opinion
uv run python src/root_cause.py 1          # explain alert 1 in the terminal

# LIVE (needs Docker Desktop running, with WSL integration for Ubuntu)
docker compose up -d mqtt                  # start Mosquitto
uv run python src/live_subscriber.py       # terminal 1: the twin listening
uv run python src/live_publisher.py        # terminal 2: the BMS sending
uv run python src/inject_fault.py ahu-left-on      # terminal 3: break something
uv run python src/inject_fault.py building-offline B3
uv run python src/inject_fault.py clear

uv run python src/check_module5.py         # the whole "how to check it works", 10 checks
uv run python -m pytest -v                 # all unit tests
uv run python -m uvicorn api:app --app-dir src --reload
```
Browser: http://127.0.0.1:8000/alerts, http://127.0.0.1:8000/alerts/summary, http://127.0.0.1:8000/alerts/1/context, http://127.0.0.1:8000/documents/AHU3_manual.pdf

**Files added:** `src/baselines.py`, `src/detectors.py`, `src/detect_history.py`, `src/ml_anomaly.py`, `src/live_publisher.py`, `src/live_subscriber.py`, `src/inject_fault.py`, `src/root_cause.py`, `src/energy_factors.py`, `src/check_module5.py`, `tests/test_early_warning.py`, `mosquitto/mosquitto.conf`. **Changed:** `src/models.py` (Alert, LiveReading), `src/api.py`, `src/rebuild.py`, `docker-compose.yml`, `.gitignore`, `pyproject.toml`.
