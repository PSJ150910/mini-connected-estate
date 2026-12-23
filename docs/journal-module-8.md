# Learning journal

## Module 8: Twin dashboard and 3D viewer

**Date:** 23 Dec 2026
**Goal:** put everything from Modules 1 to 7 on one screen that a facilities manager can use without knowing any code.
**Result:** a web dashboard with 7 pages and a clickable 3D model of the campus. Rooms are coloured by temperature. A fault injected into the live stream appears on the alerts page by itself (3.5 seconds in our test, with no page refresh). Automatic check: **20 of 20 pass**. 10 new unit tests (62 in total) pass.

![The dashboard](../reports/dashboard.png)

---

### 1. The story of this module

Think of a car. Under the bonnet there are hundreds of parts and sensors. The driver sees a **dashboard**: speed, fuel, and a red light when something is wrong. Nobody drives by reading the engine.

Modules 1 to 7 built the engine. This module builds the dashboard.

```
data/twin.db  --->  API (src/api.py)  --->  dashboard (dashboard/)  --->  your browser
 the store room      the waiter             the dining room              you
```

### 2. Concepts I learned

**Front end and back end.** The *back end* keeps the data and the rules (our API). The *front end* is what people see (the dashboard). The front end never opens the database. It asks the API, like a customer who orders from the waiter and never walks into the kitchen. So we can change the database later, or add a phone app, without touching the other side. That is why we run **two programs in two windows**.

**Streamlit.** A free tool that turns Python into a web page. `st.metric("Hottest room", "Library")` draws a card. When you click something, Streamlit runs the page script again from the top. `st.session_state` is its memory between runs, for example which room you clicked.

**Fragment.** One piece of a page that refreshes alone. `@st.fragment(run_every=3)` means "run just this part again every 3 seconds". That is how the live alert feed works.

**Web 3D.** A browser can only draw triangles. Two free libraries do the work:
- **web-ifc** (from That Open Engine) reads the IFC file and turns every wall, room and boiler into triangles.
- **three.js** draws the triangles, with a camera and lights.

**Clicking in 3D (ray casting).** When you click, the viewer shoots a straight, invisible line from the mouse into the scene, and asks "what does this line hit first?". The answer is an object, and the object's `Name` in the IFC file is its ID.

**Linking the model to data.** The Library is called `B2-202` in the 3D model, and `B2-202` in the database. Same ID, so a click can fetch its sensors, repairs and alerts. This is the payoff of the ID matching in Module 2. Without it, the 3D model would be only a picture.

**Dashboard design.** Three rules we followed:
1. The most urgent things come first (hottest room, open alerts, overdue safety checks).
2. A colour always means something (blue cold, green comfortable, amber warm, red too hot).
3. Never colour alone: there is always a number or a word too, because about 1 in 12 men is colour-blind.

**Honest "now".** If a sensor goes silent, a bad dashboard keeps showing its last number. Ours shows "no data" when a live reading is older than 60 seconds, or a recorded one older than 1 hour.

### 3. The pages

| Page | Question it answers | Comes from |
|---|---|---|
| Estate overview | What needs me first? | all modules |
| Building | How is this block doing? | 1, 2, 4 |
| Room | What is happening in this room, and what was repaired? | 2, 4, 5 |
| Alerts | What is wrong, why, and what does it cost? | 5 |
| Data quality | Can I trust these numbers? | 3 |
| Compliance | Which legal safety checks are overdue? | 6 |
| Handover | Is the building model complete? | 7 |

In the sidebar you choose **Recorded** (any moment from March to August 2026) or **Live** (the MQTT stream from Module 5). It opens on 18 March 2026 at 11:00, when the Library heating valve was stuck.

### 4. Hands-on steps

**Round 1: open the dashboard.** Two Ubuntu windows, both in `~/projects/mini-connected-estate`:
```
uv run python -m uvicorn api:app --app-dir src        # window 1: the API
uv run streamlit run dashboard/app.py                 # window 2: the dashboard
```
Open http://localhost:8501 in your browser.

**Round 2: click around.** Click the amber room. Read its temperature and last repair. Press *Ground Floor*. Click a grey box in a plant room. Open the *Handover* page and click a red box.

**Round 3: prove the number is right.** Open http://127.0.0.1:8000/docs, find `GET /twin/rooms`, press *Try it out*, type `2026-03-18T11:00:00` in `at`, press *Execute*, and find `B2-202`. It must be the same number as on the dashboard.

**Round 4: go live.** Three more windows:
```
docker compose up -d mqtt
uv run python src/live_subscriber.py                                   # window 3
uv run python src/live_publisher.py --start "2026-06-02 16:00"         # window 4
```
Choose *Live* in the sidebar, open *Alerts*, and leave the browser alone. Then in window 5:
```
uv run python src/inject_fault.py ahu-left-on
```
Within a minute the alert appears by itself. Clean up with `uv run python src/inject_fault.py clear`, then Ctrl+C in windows 3 and 4.

**Round 5: the friend test.** Give a friend the open dashboard and say only: *"Find the hottest room and its last repair."* Do not help. Write down where they stop or click the wrong thing:

| What they did | Where they got stuck | What I would change |
|---|---|---|
| | | |

### 5. How to check it works

`uv run python src/check_module8.py` works on a copy of the database, so nothing of yours changes.

| Plan says | What the check does |
|---|---|
| Clicking a room shows the same readings the API returns | Selects each of the 15 rooms with sensors and compares the panel with the API |
| An injected fault appears without refreshing | Adds an alert and lets the page do its 3-second refresh. The real MQTT version is Round 4 |
| Your friend completes the task | Only you can do this one (Round 5) |
| (extra) | All 7 pages open; all 18 rooms and 20 assets have the same ID in the model and the database; old readings are never called live |

### 6. What broke and how we fixed it

| Problem | Cause | Fix |
|---|---|---|
| The campus was a tiny strip in the middle of the screen | Three buildings in one 130 m line | The viewer draws them in rows, closer together. The IFC file is not changed, and the page says so |
| The outline was one click behind | We sent "selected" to the viewer before reading the new click | Read the click first, then draw |
| "Why?" blamed the boiler for a live fault in one classroom | A Module 5 bug: for live alerts it looked at the recorded history, where that room was fine | Live alerts now use the live readings, and it correctly points at the room's heating valve |

### 7. New files

- `dashboard/app.py` (menu and sidebar), `dashboard/views/` (one file per page), `dashboard/ui.py` (colours, 3D view, charts), `dashboard/api_client.py` (the only file that talks to the API)
- `dashboard/viewer/source/viewer.js` is the 3D viewer. `dashboard/viewer/frontend/` holds the ready-built version, so you don't need Node.js. Rebuild only if you change it: `cd dashboard/viewer/source && npm install && npm run build`
- `src/check_module8.py`, `tests/test_dashboard.py`, `.streamlit/config.toml`
- New API addresses in `src/api.py`: `/twin/status`, `/twin/rooms`, `/twin/rooms/{id}/trend`, `/rooms/{id}/work-orders`, `/assets`, `/models/{name}`

**Next (Module 9):** ask the building questions in plain English, with a local AI model that answers from our own data.
