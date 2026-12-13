# Learning journal

## Module 7: BIM-to-FM handover validator

**Date:** 13 Dec 2026
**Goal:** check automatically that the building model holds everything the maintenance team needs (manufacturer, serial number, install date, service interval, O&M manual), and give a clear pass or fail.
**Result:** done. The requirements are written in plain English, turned into an official **IDS 1.0** file, and checked with **ifctester**. The contractor's model **fails with exactly the 13 gaps we planted** (13 of 20 assets complete). After the fixes the same check **passes 183 of 183**. The bare Module 1 model fails clearly (0 of 20 assets). Reports come out as HTML, PDF and BCF, and the API has a new `POST /handover/validate` that accepts an uploaded IFC file. Automatic check: **23 of 23 pass**. 15 new unit tests (52 in total) pass.

![Handover report](../reports/handover_report.png)

---

### 1. The story of this module

Picture the day a new school building is finished. The builder hands over the keys, and also a BIM model: a 3D file with every boiler, pump and fire panel in it.

Five years later, boiler BLR-02 breaks down on a cold January morning. The engineer asks: *"What's the serial number? Is it still under warranty? Where's the manual?"* Somebody opens the model and finds... the boiler is there, nicely drawn, but every box is empty. The builder never filled them in, nobody checked, and the people who knew have left.

That happens all the time in real projects. The fix is simple to say: **check the model on handover day, against an agreed list, before you accept it.** Doing that by hand for hundreds of assets is boring and people miss things, so we make the computer do it.

The module has five pieces:

```
1. REQUIREMENTS   plain English: "every boiler needs a serial number"      docs/handover_requirements.md
                  the same rules as a table                               data/reference/handover_requirements.csv
2. IDS            the rules as an official, computer-checkable file       data/reference/handover_requirements.ids
3. THE MODEL      what the contractor handed over (with gaps)            data/raw/ifc/campus_handover.ifc
4. THE CHECK      ifctester reads the IDS and the model -> pass/fail per asset, per rule
5. THE REPORT     HTML + PDF for people, BCF for BIM tools, JSON from the API
```

---

### 2. Concepts I learned

#### BIM-to-FM handover
**BIM** (Building Information Modelling) is the 3D model plus the data on every object. **FM** (Facilities Management) is the team that runs the building for the next 30 to 60 years. "Handover" is the moment the information passes from the people who **built** it to the people who will **run** it. The building costs money once; running it costs about 3 to 5 times more over its life, so this data matters more than the 3D shapes.

#### Information requirements (ISO 19650)
ISO 19650 is the international standard for managing information on building projects. Its key idea: **say what information you need before the job starts**, so the contractor can't say "you never asked". There are a few levels; the one we wrote is the **AIR, Asset Information Requirements**: what data each asset must carry. Ours is `docs/handover_requirements.md`. It has seven rules for equipment (R01 to R07) and three for rooms (R08 to R10).

A requirement must be **checkable**. "Good data on boilers" is not checkable. "Every boiler has a serial number" is.

#### IFC property sets
In an IFC file every object (a boiler, a room) has a few built-in **attributes** like `Name`, `Tag`, `Description`. Everything else goes in **property sets**: named bags of properties attached to the object.

```
IfcBoiler "BLR-01"   (attributes: Name=BLR-01, Tag=BLR-01)
 ├─ Pset_ManufacturerTypeInformation:  Manufacturer = "Ideal Heating", ModelLabel = "Evomax 2 150"
 ├─ Pset_ManufacturerOccurrence:       SerialNumber = "EVX150-1907-0441"
 └─ GA_AssetMaintenance:               InstallationDate = 2019-08-01, ServiceIntervalMonths = 12, OMManual = "Boiler_manual_Evomax.pdf"
```

- Sets starting with **`Pset_`** are **standard**: buildingSMART defined them, so every BIM tool knows them. Always use a standard one if it exists.
- When there is no standard one (there is none for "service interval"), you make your own. Ours is `GA_AssetMaintenance` (GA = Greenfield Academy). **Never** start your own set with `Pset_`: that name space belongs to the standard.
- Every value has a **type**: `IfcLabel` (text), `IfcInteger` (whole number), `IfcDate` (a date). "12 months" typed into a text box is an `IfcLabel`, not a number, and a computer can't plan maintenance from it.

#### IDS (Information Delivery Specification)
IDS is **buildingSMART's open standard (version 1.0, 2024) for writing requirements so a computer can check them**. It is an XML file. Each **specification** has two halves:

```
APPLICABILITY  "this rule is about ..."      every IfcBoiler            (and there must be at least 1)
REQUIREMENTS   "... and each one must have"  Tag matching [A-Z]+-[0-9]{2}
                                             Pset_ManufacturerOccurrence.SerialNumber, type IfcIdentifier
                                             GA_AssetMaintenance.ServiceIntervalMonths, IfcInteger, 1 to 60
```

The building blocks are called **facets**: entity (which class), attribute, property, classification, material, partOf. We used three. A requirement can just say "must exist", or limit the value with a **restriction**: a pattern (a regular expression, like Module 6) or bounds (min and max).

Why bother with a standard instead of our own Python checks? Because the **contractor can run the same IDS file in their own tool** (Revit, Archicad, Bonsai, Solibri all read IDS) **before** they send us the model. One file, everyone checks the same thing. That is what "open standard" buys you.

We don't type the XML by hand. `src/make_ids.py` builds it from our CSV, then reads it back with **the official IDS XML schema** check, so we know it is a valid IDS file.

#### ifctester
**ifctester** is the free, open-source IDS checker from the IfcOpenShell team (the same people as Module 1). You give it an IDS and an IFC model; for every specification and every requirement it gives pass or fail, the objects that failed, and why. It also writes reports: HTML, JSON, ODS spreadsheet, and **BCF**.

#### BCF (BIM Collaboration Format)
BCF is the standard "issue ticket" format for BIM: each issue says *what is wrong* and *which object* (by its GlobalId). Open a BCF file in Bonsai, Revit, Navisworks or Solibri, click an issue, and the tool **jumps to that object**. Our check writes `handover_issues.bcf` with 13 issues, so the contractor can fix them in their own tool without hunting.

#### Acceptance testing
A formal pass or fail against criteria **agreed in advance**. No "mostly fine". Our rule (section 4 of the requirements): pass only if every asset type is present and every asset meets every rule. Our script has a `--strict` switch that returns exit code 1 on fail; that is how a real company plugs the check into an automatic pipeline (CI) so a failing model can't be accepted by accident.

---

### 3. The planted gaps (our answer key)

Our Module 1 model has the shapes and tags but **no** maintenance data. So `src/make_handover_model.py` plays the contractor: it copies their data sheet (`data/raw/handover/contractor_asset_data.csv`) into a new model, `campus_handover.ifc`, **mistakes and all**. The mistakes are realistic ones, and they are listed in `data/answer_key/handover_gaps.csv` so we can prove the check finds exactly them:

| Asset | Problem | Kind of mistake |
|---|---|---|
| AHU-03 | Service interval typed as "12 months" | Right info, wrong type (text, not a number) |
| BLR-02 | No serial number, no O&M manual | Missing (Module 5 already spotted the missing manual!) |
| CAL-02 | Install date "13/05/2019" | Wrong format (UK style, not YYYY-MM-DD) |
| DB-03 | Service interval 0 | Out of range |
| FAP-02 | No manufacturer | Missing |
| LIFT-01 | Tag "Lift 1" | Site nickname, not the estate ID |
| PV-01 | Nothing at all (6 gaps) | A separate solar installer sent no data |

13 gaps across 7 assets. The other 13 assets are complete.

---

### 4. Your hands-on steps

Do these in order on your laptop (Ubuntu on WSL). The full commands are in the cheat sheet at the end.

**Step 1. Read the requirements in plain English.** Open `docs/handover_requirements.md`. For each rule, say out loud why the FM team needs it. Then open `data/reference/handover_requirements.csv` and see the same rules as a table.

**Step 2. Turn them into IDS.** Run `src/make_ids.py`. Open `data/reference/handover_requirements.ids` in VS Code and find the boiler specification: its `applicability` (IFCBOILER, minOccurs 1) and its 7 requirements. Try this: change `max=60` to `max=6` in the CSV, run `make_ids.py` again, run the check, and watch the 12-month boilers fail. Then put it back.

**Step 3. Run ifctester on the models.**
- `src/handover_report.py data/raw/ifc/campus.ifc`: the Module 1 model. **FAIL, 0 of 20 assets.** It has no equipment data at all.
- `src/handover_report.py`: the contractor's model. **FAIL, 13 of 20 assets, 13 things to fix.**
- Open `reports/handover/campus_handover/handover_report.html` in your browser (from WSL: `explorer.exe reports/handover/campus_handover/handover_report.html`). Hover the column headers. Then open `ifctester_report.html` next to it: that is ifctester's own report, and it should agree with ours.

**Step 4. Fix some failures in Bonsai** (Windows side). Bonsai is the free BIM add-on for Blender.
1. Install Blender (4.2 or newer) from blender.org. In Blender: *Edit > Preferences > Get Extensions*, search **Bonsai**, Install.
2. *File > Open IFC Project* and pick `\\wsl$\Ubuntu\home\<you>\projects\mini-connected-estate\data\raw\ifc\campus_handover.ifc`.
3. Fix **FAP-02**: select it (search the outliner for FAP-02), go to the *Object Properties* tab, open **Property Sets**, open `Pset_ManufacturerTypeInformation`, add the missing `Manufacturer` = `Advanced`.
4. Fix **LIFT-01**: same tab, **IFC Attributes** panel, change `Tag` from `Lift 1` to `LIFT-01`.
5. Fix **AHU-03**: in `GA_AssetMaintenance`, delete `ServiceIntervalMonths` and add it again as type **IfcInteger** with value `12`. (You can't just retype it: the *type* is what's wrong.)
6. *File > Save IFC Project* (same file). Panel names can shift a little between Bonsai versions; if something isn't where I said, look in the same tab.
7. Bonus: Bonsai's *Quality and Coordination* tab can open `handover_issues.bcf`. Click an issue and Bonsai selects the guilty object.

Then run `src/handover_report.py` again: you should be down from **13** to **10** things to fix.

**Step 5. The contractor fixes the rest.** Some facts you can't invent at your desk, like a serial number on a data plate. The contractor sends them back as `data/raw/handover/contractor_corrections.csv`. Run `src/apply_corrections.py`. It only changes values that are still wrong, so the 3 you fixed in Bonsai are skipped ("already right"). Run the report a third time: **PASS, 183 of 183.** Open the PDF too: that's what you'd attach to the acceptance certificate.

**Step 6. Use the API.** Start the API, open http://127.0.0.1:8000/docs, find `POST /handover/validate`, click *Try it out*, upload `campus_handover.ifc` and see the JSON. Change `report` to `html` or `pdf`.

**Step 7. Put things back.** Your Bonsai and correction edits changed `campus_handover.ifc`. To get the original gaps back for practice: `git checkout data/raw/ifc/campus_handover.ifc`.

---

### 5. How to check it works (`src/check_module7.py`, 23 checks)

It works on **throwaway copies**, so your real models are never touched.

| Plan says | What the check does | Result |
|---|---|---|
| (extra) The IDS is valid | Builds it and reads it back with the official IDS 1.0 XML schema | pass, 9 specifications |
| The report fails on the gaps you know are there | Compares every failing (asset, property) pair with `handover_gaps.csv` | exactly 13, none missed, none extra |
| After you fix them, the same check passes | Applies all 13 fixes, runs `handover_report.py --strict` | PASS, exit code 0, 183/183 |
| (extra) Fixes are safe to repeat | Runs the corrections a second time | 0 changes |
| (extra) It catches a new gap | Deletes one serial number from the fixed model | only BLR-01 SerialNumber fails |
| A model with no equipment data fails clearly | Checks the bare Module 1 model | FAIL, 0 of 20 assets, only rooms pass |
| (extra) A model with no equipment at all | Deletes every asset from a copy | FAIL, names all 8 missing asset types |
| (extra) Reports | HTML, PDF, ifctester HTML, BCF (13 issues), CSV | all written |
| Add a /handover/validate endpoint | Uploads the gappy and fixed models; a .txt file; a broken .ifc | FAIL with 13 / PASS / 400 / 400 |

Unit tests (`tests/test_handover.py`, 15) build a **tiny model with one boiler** in memory and break it one way at a time: missing serial, interval 0 and 61, "12 months", UK date, manual that isn't a PDF, nickname tag, an empty model.

---

### 6. What broke and how we fixed it

| Problem | Cause | Fix | Lesson |
|---|---|---|---|
| The date `13/05/2019` passed the check at first | Saying "type must be IfcDate" only checks the **type label**, not what's written inside | Added a pattern rule: `[0-9]{4}-[0-9]{2}-[0-9]{2}` | Test your checker with bad data, not just good data |
| Every specification lost its ID (AHU, BLR ...) after reading the IDS file back | A small bug in ifctester 0.9.0: it **writes** `identifier` but forgets it when **reading** | `load_ids()` reads the identifiers from the XML ourselves and puts them back | Open-source tools have bugs too; work around it, and keep the workaround in one place |
| `RuntimeError: No schema loaded` when writing the ifctester report | Our function opened the IFC file, returned, and Python threw the file away; the report still pointed at it | Open the model once in `run()` and keep it until the reports are written | An object you still need must stay "alive" |
| `invalid literal for int()` on the empty model | Adding up an empty table of True/False gave an empty string, not 0 | Count with `sum(bool(ok) for ok in ...)` | Always test the "nothing there" case |
| "Missing" showed as a long technical sentence for some rows | ifctester words the same problem in different ways | `plain_reason()` translates them all | Reports are for people: say it their way |

---

### 7. Command cheat sheet

```
cd ~/projects/mini-connected-estate
git pull                                    # get Module 7
uv sync                                     # installs ifctester and python-multipart

# Step 2: requirements -> IDS
uv run python src/make_ids.py

# Step 3: check models (reports go to reports/handover/<model name>/)
uv run python src/handover_report.py data/raw/ifc/campus.ifc     # bare model: FAIL, 0/20
uv run python src/handover_report.py                             # contractor's model: FAIL, 13 gaps
explorer.exe reports/handover/campus_handover/handover_report.html

# Step 4: fix 3 in Bonsai (Windows), save, then check again -> 10 gaps
uv run python src/handover_report.py

# Step 5: contractor's corrections, then check again -> PASS
uv run python src/apply_corrections.py
uv run python src/handover_report.py --strict ; echo "exit code: $?"

# Start again with the original gaps
git checkout data/raw/ifc/campus_handover.ifc
uv run python src/make_handover_model.py    # or rebuild it from the contractor's sheet

uv run python src/check_module7.py          # the plan's "how to check it works", 23 checks
uv run python -m pytest -v                  # all unit tests (52)
uv run python src/rebuild.py                # now also writes the handover report (step 12)

# API
uv run python -m uvicorn api:app --app-dir src --reload
curl -F "file=@data/raw/ifc/campus_handover.ifc" http://127.0.0.1:8000/handover/validate
curl -F "file=@data/raw/ifc/campus_handover.ifc" "http://127.0.0.1:8000/handover/validate?report=pdf" -o handover.pdf
```

Browser: http://127.0.0.1:8000/docs (try `POST /handover/validate`), http://127.0.0.1:8000/handover/requirements (downloads the IDS file).

**Files added:** `docs/handover_requirements.md`, `data/reference/handover_requirements.csv`, `data/reference/handover_asset_types.csv`, `data/reference/handover_requirements.ids`, `data/raw/handover/contractor_asset_data.csv`, `data/raw/handover/contractor_corrections.csv`, `data/raw/ifc/campus_handover.ifc`, `data/answer_key/handover_gaps.csv`, `src/handover.py`, `src/make_ids.py`, `src/make_handover_model.py`, `src/apply_corrections.py`, `src/handover_report.py`, `src/check_module7.py`, `tests/test_handover.py`, `reports/handover_report.png`. **Changed:** `src/api.py` (2 endpoints), `src/rebuild.py` (step 12), `.gitignore` (generated reports), `pyproject.toml`, `uv.lock`, `README.md`.

**Next (Module 8):** the twin dashboard and 3D viewer. Its *Handover* page will show this report, and clicking a red asset in 3D will open what's missing.
