# Learning journal

## Module 6: Compliance register (the golden thread)

**Date:** 11 Dec 2026
**Goal:** prove, for every asset and building, that the safety checks the law requires were done on time, and show the whole estate's gaps on one screen.
**Result:** done. 18 certificates are read straight out of the PDFs, linked to their asset, and turned into a register of **21 required checks**. Today (11 Dec 2026): **10 overdue, 3 missing, 8 in date**. The estate matrix shows Block A at **25%** compliant, Block B **33%**, Block C **57%**. Automatic check: **17 of 17 pass**. 16 new unit tests (37 in total) pass. The register also works on PostgreSQL.

![Compliance matrix](../reports/compliance_matrix.png)

---

### 1. The story of this module

Imagine a fire officer walks into Greenfield Academy and asks: *"Show me that your fire alarms, wiring, boilers, water and asbestos are all checked on time."*

Before this module, the honest answer was: *"The certificates are somewhere on the shared drive, in files called `scan0043.pdf` and `EICR DB2 final v2.pdf`."* Someone would spend a day opening PDFs and typing dates into a spreadsheet, and the spreadsheet would be out of date the next week.

Now the twin answers in one click:

- **Block A's fire alarm** service ran out on **2 December 2026**, 9 days ago.
- **Block C's fire risk assessment** ran out **427 days ago** (10 Oct 2025). That is the most serious gap on the estate.
- **No building has an emergency lighting certificate at all.** The law expects one every year, but nobody ever filed one.
- Two things run out in the next 90 days: Block A's asbestos review (3 Feb 2027) and Block C's fire alarm (8 Mar 2027).

The module has five pieces:

```
1. RULES        compliance_types.csv: what the law requires, for what, how often
2. EXTRACTION   PDF ─► pdfplumber ─► text ─► regular expressions ─► facts (dates, result, engineer)
3. LINKING      each certificate ─► its asset or building, using the ONE ID from Module 2
4. STATUS       due date vs today ─► in date / due soon / overdue / missing ─► matrix
5. THE THREAD   every new, renewed or withdrawn certificate ─► audit log (Module 3), never deleted
```

---

### 2. Concepts I learned

#### Statutory compliance = checks the law requires
"Statutory" means "required by a statute" (a law). If a school skips them and something goes wrong, people can be prosecuted. We put the rules in one small table, `data/reference/compliance_types.csv`:

| Check | Applies to | How often | Law or standard |
|---|---|---|---|
| Fire alarm service | each fire panel (FAP) | 6 months | BS 5839-1; Fire Safety Order 2005 |
| Fixed wiring test (EICR) | each distribution board (DB) | 5 years | Electricity at Work Regulations 1989; BS 7671 |
| Gas safety check | each boiler (BLR) | 12 months | Gas Safety (Installation and Use) Regulations 1998 |
| Legionella risk assessment | each calorifier (CAL) | 2 years | HSE ACOP L8 / HSG274 (2 years is normal practice) |
| Lift thorough examination | each lift | 6 months | LOLER 1998 (passenger lifts) |
| Asbestos survey review | each building | 12 months | Control of Asbestos Regulations 2012, regulation 4 |
| Fire risk assessment | each building | 12 months | Fire Safety Order 2005, article 9 |
| Emergency lighting test | each building | 12 months | BS 5266-1 (3-hour test every year) |

- **Why a CSV and not code?** A compliance manager can read and change it without being a programmer. When a rule changes, you edit one line, not five scripts.
- **Applies to an asset type or a building.** "Every boiler needs a gas check" becomes, for OUR campus, "BLR-01, BLR-02 and BLR-03 each need a gas check". That list of 21 **requirements** is the backbone of the register.
- **A requirement with no certificate is the most dangerous row**, because nothing on the shared drive reminds anyone it exists. That's why the register starts from what the law requires, not from the files we happen to have.
- Real-world note: in practice the legionella assessment covers a building's whole water system. We tie it to the hot water calorifiers to keep it simple, so Block B (no calorifier) shows "n/a".

#### The golden thread
- The **Building Safety Act 2022** (UK, after the Grenfell Tower fire in 2017) says the safety information about a building must be **accurate, up to date, and traceable for its whole life**. That's the "golden thread".
- By law it is required for "higher-risk buildings" (18 m or 7 storeys and above, with homes). A school usually isn't one, but councils and academy trusts use the same idea as best practice, and the Department for Education expects schools to keep these records.
- In our twin, the golden thread means three things:
  1. **Complete:** every requirement is listed, even when there's no certificate (MISSING).
  2. **Current:** the status is calculated from today's date every time you ask, never typed in.
  3. **Traceable:** you can see every certificate ever filed for an asset, who added it, when and why, and prove the PDF was not swapped.

#### Document extraction with pdfplumber and regular expressions
- **pdfplumber** opens a PDF and gives back its text. (Module 2 used `pypdf`; pdfplumber is better with tables and positions, which real certificates often have.)
- A **regular expression** (regex) is a pattern for finding text. Our pattern for the inspection date:
  ```
  (?im)^Date of inspection:\s*(.+)$
  ```
  - `(?i)` ignore upper/lower case, `(?m)` make `^` and `$` mean start and end of each LINE
  - `\s*` skip any spaces
  - `(.+)` **capture** everything after it. That captured part is the answer: `08 September 2026`
- Then `pd.to_datetime("08 September 2026", dayfirst=True)` turns words into a real date the computer can compare. **dayfirst=True** matters: `03/04/2026` is **3 April** in the UK but 4 March in the USA. (Remember Block C's swapped dates in Module 2!)
- **Classifying:** the first line of each PDF is its title. If it contains "gas safety" it's a GAS certificate; if it contains nothing we know, it's not a certificate (the 6 O&M manuals).
- **Warnings instead of crashes:** if a certificate has no inspection date, no result, or names another site, the extractor writes a warning. A missing fact on a certificate means it isn't proof. Result: **18 certificates, 0 reading problems**, and every date equals what Module 1 wrote into the PDF.

#### Linking each certificate to its asset
- `scan0043.pdf` says "Admin Block fire panel". Module 2's matcher already worked out that this means **FAP-03**, and stored it in the `documentlink` table. Module 6 simply **reuses that one ID**. This is the payoff of Module 2: we never match names twice.
- **A sanity check:** a gas certificate linked to a fire panel would be a mistake, so the loader checks that the certificate type fits the asset type.

#### Status logic: four words
```
no current certificate        -> MISSING   (red)
due date already passed       -> OVERDUE   (orange)
due within the next 30 days   -> DUE SOON  (amber: book the contractor now)
otherwise                     -> IN DATE   (green)
```
- **Due today counts as due soon, not overdue**, because the engineer can still come today. Edge cases like this are exactly what the unit tests pin down (`tests/test_compliance.py`: yesterday, today, 30 days, 31 days).
- **Which due date?** A certificate prints its own "Next inspection due". We also calculate **inspection date + the legal frequency** in **calendar months** (8 Sep + 6 months = 8 Mar; 31 Aug + 6 months = 28 Feb). The register uses **the earlier of the two**, the safe choice.
  - Example: Block C's fire alarm certificate prints **10 March 2027**, but 6 calendar months from 8 September is **8 March**. The register says 8 March.
  - If a certificate allows **more than 7 days longer** than the law (a contractor wrote 12 months on a 6-month check), the register adds a note. A unit test proves it.
- **Status is calculated, never stored.** If we saved "in date" in the database, it would silently become a lie the day the certificate expires. Every endpoint can take `as_of=` to see the estate on any date, past or future.

#### Current, superseded, withdrawn (never delete!)
- When a renewed certificate arrives, the old one is **not deleted**. It becomes **superseded**, and points to the certificate that replaced it.
- A certificate that turns out to be wrong (wrong site, wrong asset) is **withdrawn** with a reason. It stops counting but stays on record.
- Why? An auditor may ask, *"Was the lift examined in April 2026?"* If we deleted the April certificate when October's arrived, we couldn't prove it.
- The rule (in `choose_current`): for each check on each asset, the newest certificate that isn't withdrawn is **current**.

#### Traceability: audit log + fingerprints
- The **audit log from Module 3** now watches the `certificate` table. Every insert, supersede and withdrawal is written with **who** and **why**, and the log itself can't be edited or deleted (the check tries to delete it and is blocked).
- A **SHA-256 fingerprint** of each PDF is stored. Change one byte of the file and the fingerprint is completely different, so a swapped or edited certificate is caught. The check re-fingerprints every PDF and compares.
- Decisions people make (adding or withdrawing) are also written to `data/manual/certificate_decisions.csv`, so `rebuild.py` repeats them. Same idea as Module 2's `review_decisions.csv`: **the raw files plus human decisions are the truth; the database can always be rebuilt from them.**

#### Estate-wide thinking: the matrix
- Rows = buildings, columns = checks. Each cell shows the **worst** status in that building: if one of two fire panels is overdue, the cell is overdue. A manager needs to see the problem, not an average that hides it.
- **n/a** (grey) = nothing in that building needs this check (Block B has no lift).
- **Compliance %** = share of required items that are in date (or due soon). It's the number a trust board asks for, but the cells tell you *what* to fix.
- Colours always come **with a word** (In date, Overdue, Missing), never colour alone, so colour-blind readers and black-and-white printouts still work.

---

### 3. What the register found (11 Dec 2026)

| Building | Missing | Overdue | In date | Compliant |
|---|---|---|---|---|
| Block A - Teaching | 1 (emergency lighting) | 5 (fire alarm, FRA, gas, legionella, lift) | 2 | 25% |
| Block B - Science and Library | 1 (emergency lighting) | 3 (asbestos, EICR, fire alarm) | 2 | 33% |
| Block C - Admin and Staff | 1 (emergency lighting) | 2 (FRA, gas) | 4 | 57% |

- Module 1 created **9 expired certificates** (as of 23 Nov 2026). All 9 show as overdue. By today a 10th has joined them: Block A's fire alarm, due 2 Dec. On 23 Nov it was amber (due soon); now it is orange. **That's why status must be calculated live.**
- The same facts were half-visible in Module 3's data trust checks (TIME-03 and CONS-02). The difference: Module 3 asked *"is the data healthy?"*; Module 6 asks *"is the building legal?"* and also finds what is **missing**, which a data check on existing files never can.

---

### 4. New API endpoints

| Address | What it gives |
|---|---|
| `GET /compliance` | The whole register. Filters: `?building=B1`, `?status=overdue`, `?check=GAS`, `?as_of=2026-11-23` |
| `GET /compliance/expiring?days=30` | What runs out in the next N days (already-overdue items are in `/compliance?status=overdue`) |
| `GET /compliance/matrix` | Building x check, worst status per cell, plus compliance % per building |
| `GET /compliance/types` | The rules: what, how often, which law, why it matters |
| `GET /compliance/history/{id}` | The golden thread for one asset or building: every certificate ever filed, plus its audit log entries |

Each register row includes `pdf: /documents/<file>`, so one click opens the actual certificate (the endpoint from Module 5).

---

### 5. How to check it works (`src/check_module6.py`, 17 checks)

It runs on **throwaway copies** of the database, PDFs and decision files, so your real data is never touched.

| Plan says | What the check does | Result |
|---|---|---|
| Every expired certificate from Module 1 shows as overdue | Reads Module 1's own `DOCUMENTS` table as the answer key, compares on 23 Nov and today | 9 of 9, then 10 of 10 |
| Removing a certificate turns its cell red | Withdraws Block B's fire risk assessment | cell: In date -> **Missing**, logged with name and reason |
| The expiring-soon list matches a hand count | 23 Nov, 30 days: FAP-01. 11 Dec, 90 days: B1 asbestos, FAP-03. Same through the API | match |
| (extra) Renewals | Makes a new fire alarm PDF for FAP-01 and files it | Overdue -> **In date**; old one kept as superseded; 3 audit entries |
| (extra) Traceable | Every certificate has an INSERT in the audit log; every PDF matches its fingerprint; audit log can't be deleted | pass |
| (extra) Rebuild | Deletes all certificates in the copy and reloads | renewal and withdrawal come back exactly |

---

### 6. What broke and how we fixed it

| Problem | Cause | Fix | Lesson |
|---|---|---|---|
| Fire alarm due date was 16 Jul on the PDF but 14 Jul by the rule | Module 1 counted a month as 30.44 days; the law counts calendar months | Use the earlier date, add a note when the gap is over 7 days | Never trust one date source blindly; pick the safe one |
| `Cannot subtract tz-naive and tz-aware` on PostgreSQL only | PostgreSQL hands dates back with a time zone, SQLite without | Convert to UTC, then drop the zone (we only need the date) | Test on every database you support (again!) |
| The "9 expired" check could pass by luck | Compared asset IDs only, but Block A has TWO building checks (asbestos and FRA) under the same ID B1 | Compare (check, asset) pairs | A test can pass by luck: make it compare exactly what you mean |
| Pandas warning when drawing the matrix | Filling a number column with the text "n/a" | Convert the table to text first, then fill | Read warnings: they become errors in the next version |
| Nothing showed as "missing" at first | Every asset we expected already had a certificate | Added emergency lighting, a real legal requirement nobody filed | The register must start from the law, not from the files |

---

### 7. Command cheat sheet

```
cd ~/projects/mini-connected-estate
git pull                                   # get Module 6
uv sync                                    # installs pdfplumber
uv run python src/rebuild.py               # now also loads certificates and draws the matrix

uv run python src/extract_certificates.py  # see what was read from each PDF
uv run python src/compliance_report.py     # register, matrix, expiry list (today)
uv run python src/compliance_report.py --as-of 2026-11-23 --days 30   # any date

# File a renewed certificate (try it!)
uv run python src/make_sample_certificate.py "Fire Alarm Service Certificate" \
    "Fire Alarm Control Panel, Teaching Block" 2026-12-09 6 inbox/FireAlarm_TeachingBlock_Dec2026.pdf
uv run python src/certificate_admin.py add inbox/FireAlarm_TeachingBlock_Dec2026.pdf \
    --entity FAP-01 --user Jaswanth --reason "Fire alarm serviced"
uv run python src/certificate_admin.py withdraw "scan0043.pdf" --user Jaswanth --reason "Wrong site"

uv run python src/check_module6.py         # the plan's "how to check it works", 17 checks
uv run python -m pytest -v                 # all unit tests (37)
uv run python -m uvicorn api:app --app-dir src --reload
```
Note: `certificate_admin.py add` copies the PDF into `data/raw/docs` and writes to `data/manual/`. Those are real project files, so after practising, `git status` shows them; use `git checkout data/manual` and delete the practice PDF if you don't want to keep it, then `rebuild.py`.

Browser: http://127.0.0.1:8000/compliance, http://127.0.0.1:8000/compliance/matrix, http://127.0.0.1:8000/compliance/expiring?days=90, http://127.0.0.1:8000/compliance/history/FAP-01. Open `reports/compliance_matrix.html` and hover a cell to see the assets behind it.

**Files added:** `data/reference/compliance_types.csv`, `src/compliance.py`, `src/extract_certificates.py`, `src/certificate_store.py`, `src/load_compliance.py`, `src/compliance_report.py`, `src/certificate_admin.py`, `src/make_sample_certificate.py`, `src/check_module6.py`, `tests/test_compliance.py`, `reports/compliance_matrix.png`, `reports/compliance_matrix.html`, `reports/compliance_register.csv`. **Changed:** `src/models.py` (ComplianceType, Certificate), `src/audit.py` (watches certificates), `src/api.py`, `src/rebuild.py`, `src/copy_to_postgres.py`, `pyproject.toml`, `uv.lock`.

**Next (Module 7):** the BIM-to-FM handover validator. Module 5 already noticed there is no O&M manual for boiler BLR-02; Module 7 checks a model against a full list of handover requirements.
