"""QUICK ANSWERS: the chat without any AI model (Module 10).

An AI model is slow and has a daily limit on the free website. Most questions about a building are simple, so
normal code can answer them in about a second:
  0. Say it in our own words.  "cafeteria" -> "canteen" (the list is in src/same_meaning.py)
  1. Which THINGS are named?   "libary" -> the Library (B2-202), "boiler 2" -> BLR-02, "block c" -> B3
  2. Which TOPIC is it?        "hottest" -> rooms, "serviced" -> repairs, "overdue" -> safety certificates
  3. Ask the same read-only tools as the AI (src/twin_tools.py), and put the facts in a fixed sentence or table.

It never guesses. When a word is left over that it does not know ("warranty"), it says so, and does not answer.
That is the price of having no AI: it knows our building, but it does not really understand English.

Needs only the API running. Then:   uv run python src/quick_answers.py "Which room is the hottest?"
"""

import json
import re
import sys
from datetime import datetime, timedelta
from difflib import get_close_matches

import doc_words
import twin_tools as tools
from same_meaning import WORDS

BUILDINGS = {"a": "B1", "b": "B2", "c": "B3"}
BUILDING_NAMES = (  # tried before the rooms, because "science and library block" is not the Library
    (r"science (?:and|&) library(?: (?:block|building))?|(?:science|library) (?:block|building)", "B2"),
    (r"teaching(?: (?:block|building))?", "B1"),
    (r"admin(?: (?:and|&) staff)?(?: (?:block|building))?", "B3"),
)
TYPES = (  # how people say it -> asset type
    (r"air[ -]handling units?|air[ -]handlers?|ahus?", "AHU"),
    (r"(?:gas )?boilers?|blrs?", "BLR"),
    (r"(?:hot water )?calorifiers?|hot water|cals?", "CAL"),
    (r"(?:main )?distribution boards?|fuse ?box(?:es)?|dbs?", "DB"),
    (r"fire alarm panels?|fire alarms?|fire panels?|faps?", "FAP"),
    (r"(?:passenger )?lifts?|elevators?", "LIFT"),
    (r"(?:electricity |electric )?meters?|mtrs?", "MTR"),
    (r"(?:rooftop )?solar(?: panels?| arrays?)?|pv", "PV"),
)
CHECKS = (  # how people say it -> safety check, and the title of its PDF
    (r"fire risk(?: assessments?)?|fra", "FRA", "FIRE RISK ASSESSMENT"),
    (r"gas", "GAS", "GAS SAFETY CERTIFICATE"),
    (r"eicr|electrical|(?:fixed )?wiring", "EICR", "ELECTRICAL INSTALLATION CONDITION REPORT"),
    (r"legionella", "LEGIONELLA", "LEGIONELLA RISK ASSESSMENT"),
    (r"loler", "LOLER", "LOLER THOROUGH EXAMINATION REPORT"),
    (r"asbestos", "ASBESTOS", "ASBESTOS MANAGEMENT SURVEY"),
    (r"emergency light(?:ing|s)?", "EMERG-LIGHT", "EMERGENCY LIGHTING"),
)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december")  # fmt: skip


def bag(text):
    return set(text.split())


# The words that choose a topic
DOCUMENT = bag("make model manufacturer made brand engineer issued issuer manual pdf document serial")
WHY = bag("why cause reason explain wrong")
CERTIFICATE = bag("certificate certification compliance legal safety safe overdue missing expired expire expiring "
                  "expiry inspection inspected inspect valid due assessment survey")  # fmt: skip
QUALITY = bag("trust quality reliable accurate score believe trustworthy")
REPAIR = bag("serviced service servicing repair repaired repairing job maintenance maintained history fixed "
             "contractor cost unfinished completed")  # fmt: skip
ATTENTION = bag("attention urgent priority problem issue alert warning alarm broken faulty fault first")
EQUIPMENT = bag("equipment asset where located location")
PEOPLE = bag("people person occupancy occupied busy busiest crowded empty anyone anybody someone student")
CO2 = bag("co2 co₂ ppm air stuffy ventilation carbon dioxide")
HEAT = bag("temperature hot hotter hottest warm warmer warmest cold colder coldest cool cooler coolest heat degree "
           "celsius")  # fmt: skip
ROOM = PEOPLE | CO2 | HEAT | bag("reading sensor condition room classroom comfortable")
HIGHEST = bag("hottest warmest highest most busiest maximum max worst")
LOWEST = bag("coldest coolest lowest least minimum min best")
ABOUT = bag("hi hello hey help thanks thank")

# Words that change nothing. A word that is in none of these lists is a word we do NOT understand.
FILLER = bag(
    "a about all anything compare comparison everything something also am an and any are as at be been being belong block building but by campus can could currently "
    "data date day details did do does each estate every facility find finished for format from full get give good "
    "greenfield academy has have having here how i if in info information is it its just kind kindly know last late latest "
    "level like list look many manner me measured mentioned moment much my need needs next nice now number of "
    "ok okay old on one open or our out over overview past please present professional professionally properly "
    "recent recently record recorded report right same school see select selected chosen should show since site so some "
    "still status summary table tell than that the their them there these they thing this those time to today too "
    "total type unit up us use used using utc value very want was way we well were what whats when which who whole "
    "will with work would you your check checked checking hold on-hold"
)
VOCABULARY = (
    FILLER | DOCUMENT | WHY | CERTIFICATE | QUALITY | REPAIR | ATTENTION | EQUIPMENT | ROOM | HIGHEST | LOWEST | ABOUT
)
PARTS = bag(  # words inside the names above, so that a typing mistake in them can be repaired too
    "air handling handler gas boiler hot water calorifier main distribution board fuse box fire alarm panel passenger "
    "lift elevator electricity electric meter rooftop solar array risk fixed wiring electrical legionella asbestos "
    "emergency light lighting teaching science library admin staff above below under more less higher lower ahu blr cal "
    "db fap mtr pv fra eicr loler blk am pm"
) | set(MONTHS)

# Longest first, so that "out of date" wins from "date". An s at the end is fine: "computer rooms"
OTHER_WORDS = re.compile(
    rf"(?<![\w-])(?:{'|'.join(re.escape(w) for w in sorted(WORDS, key=len, reverse=True))})s?(?![\w-])"
)

CHANGE = re.compile(
    r"^[\s,]*(?:(?:please|kindly|hi|hello|hey|can you|could you|will you|i want you to|i want to|i need you to)\s+)*"
    r"(?:close|book|order(?! of|.* by )|delete|remove|change|cancel|create|turn|switch|reset|assign|fix|update|edit|add|raise)\b"
)
EXAMPLES = (
    "Which room is the hottest?", "Show all sensor readings on 18 March 2026 at 11:00",
    "When was AHU-02 last serviced?", "Why is the Library too hot?", "Which safety certificates are overdue?",
    "Which repair jobs are open in Block B?", "Can I trust the data from Block C?", "Who made the boilers?",
)  # fmt: skip


# ---------------------------------------------------------------
# STEP 1: UNDERSTAND THE QUESTION
# ---------------------------------------------------------------
class Question:
    """What we understood of one question. Every part that is understood is taken out of `left`."""

    def __init__(self, text, at=None):
        self.rooms_list, self.assets_list = tools.api("/rooms"), tools.api("/assets")
        self.room_name = {r["id"]: f"{r['name']} ({r['id']})" for r in self.rooms_list}
        self.left = self.repair_spelling(text)
        self.can_change = not CHANGE.match(self.left)
        self.at, self.dated = at, False
        self.rooms, self.assets, self.buildings, self.types, self.not_real = [], [], [], [], []
        self.find_date()
        self.limit = self.find_limit()
        self.find_things()
        self.check = next(((code, title) for words, code, title in CHECKS if self.take(words)), None)
        self.words = {self.simple(w) for w in re.findall(r"[a-z0-9₂-]+", self.left)}
        self.unknown = [w for w in re.findall(r"[a-z0-9₂-]+", self.left)
                        if self.simple(w) not in VOCABULARY and w.strip("-")]  # fmt: skip
        self.topic = self.find_topic()

    @staticmethod
    def simple(word):
        """boilers -> boiler, repairs -> repair"""
        if word in VOCABULARY or word in PARTS:
            return word
        for end, new in (("ies", "y"), ("es", ""), ("s", "")):
            if word.endswith(end) and word.removesuffix(end) + new in VOCABULARY | PARTS:
                return word.removesuffix(end) + new
        return word

    def repair_spelling(self, text):
        """'libary temprature' -> 'library temperature'. Only when one known word is very close."""
        text = text.lower().replace("’", "'").replace("°", " ")
        text = re.sub(r"'s\b", "", text).replace("'", "")
        text = OTHER_WORDS.sub(lambda m: WORDS[m[0].removesuffix("s") if m[0] not in WORDS else m[0]], text)
        names = {w for r in self.rooms_list for w in r["name"].lower().split() if w.isalpha()}
        known = VOCABULARY | PARTS | names

        def repair(match):
            word = match[0]
            if len(word) < 3 or word in known or self.simple(word) in known or word.removesuffix("s") in names:
                return word
            close = get_close_matches(word, sorted(known), n=1, cutoff=0.8)
            if close and (close[0][0] == word[0] or len(word) == 3):
                return close[0]
            return word

        return re.sub(r"[a-z]+(?![\w-]*\d)", repair, text)

    def take(self, pattern):
        """Find these words, and take them out of the question."""
        match = re.search(rf"(?<![\w-])(?:{pattern})(?![\w-])", self.left)
        if match:
            self.left = f"{self.left[: match.start()]} , {self.left[match.end() :]}"
        return match

    def find_date(self):
        """18 March 2026, March 18th, 2026-03-18, 18/03/2026, and a time such as 11:00 or 2 pm"""
        month = "|".join(m[:3] + (f"(?:{m[3:]})?" if m[3:] else "") for m in MONTHS)
        found = None
        if m := self.take(r"(\d{4})-(\d\d?)-(\d\d?)(?:t(\d\d?:\d\d))?"):
            found = (m[1], m[2], m[3])
            if m[4]:
                self.left += f" {m[4]}"
        elif m := (  # the day comes first, as in India and Britain
            self.take(r"(\d\d?)[/.](\d\d?)[/.](\d{4})")
            or self.take(rf"(\d\d?)(?:st|nd|rd|th)?(?: of)? ({month}),?(?: (\d{{4}}))?")
        ):
            found = (m[3], m[2], m[1])
        elif m := self.take(rf"({month}) (\d\d?)(?:st|nd|rd|th)?(?:,? (\d{{4}}))?"):
            found = (m[3], m[1], m[2])
        elif self.at and self.take("yesterday"):  # the day before the day that the page shows
            before = self.at - timedelta(days=1)
            found = (str(before.year), str(before.month), str(before.day))
        clock = self.take(r"(\d\d?)(?:[:.](\d\d))? ?(am|pm)") or self.take(r"(\d\d?):(\d\d)")
        if not (found or clock):
            return
        now = self.at or datetime.fromisoformat("2026-03-18T11:00:00+00:00")
        try:
            if found:
                number = found[1] if found[1].isdigit() else 1 + [m[:3] for m in MONTHS].index(found[1][:3])
                now = now.replace(year=int(found[0] or now.year), month=int(number), day=int(found[2]))
            if clock:
                half = clock[3] if clock.re.groups > 2 else None
                hour = int(clock[1]) % 12 + 12 * (half == "pm") if half else int(clock[1])
                now = now.replace(hour=hour, minute=int(clock[2] or 0), second=0, microsecond=0)
        except ValueError:  # 31 February
            self.left += " impossible-date"
            return
        self.at, self.dated = now, True

    def find_limit(self):
        """'above 25 degrees' -> (words, the test, True when we look for high numbers)"""
        if m := self.take(r"between (\d+(?:\.\d+)?)c? (?:and|to) (\d+(?:\.\d+)?)c?"):
            low, high = sorted((float(m[1]), float(m[2])))
            return f"between {low:g} and {high:g}", lambda value: low <= value <= high, True
        if m := self.take(r"(at least|at most|minimum|maximum) (\d+(?:\.\d+)?)c?"):
            number, up = float(m[2]), m[1] in ("at least", "minimum")
            return f"of {'at least' if up else 'at most'} {number:g}", (
                lambda value: value >= number if up else value <= number), up  # fmt: skip
        if m := self.take(r"(?:above|over|more than|higher than|hotter than|warmer than|greater than) (\d+(?:\.\d+)?)c?"):
            number = float(m[1])
            return f"above {number:g}", lambda value: value > number, True
        if m := self.take(r"(?:below|under|less than|lower than|colder than|cooler than|fewer than) (\d+(?:\.\d+)?)c?"):
            number = float(m[1])
            return f"below {number:g}", lambda value: value < number, False
        return None

    def find_things(self):
        """The rooms, equipment and buildings that are named"""
        asset_ids = {a["id"] for a in self.assets_list}
        while m := self.take(r"b([1-9])-(\d{3})"):
            name = m[0].strip().upper()
            (self.rooms if name in self.room_name else self.not_real).append(name)
        for words, code in TYPES:  # AHU-02, ahu 2, AHU02, boiler 2, boiler no. 2
            while m := self.take(rf"(?:{words})[\s_-]*(?:no\.? ?|number |#)?0*(\d+)"):
                name = f"{code}-{int(m[1]):02d}"
                (self.assets if name in asset_ids else self.not_real).append(name)
        while m := self.take(r"(?:block|blk|building) ([a-z])"):
            if m[1] in BUILDINGS:
                self.buildings.append(BUILDINGS[m[1]])
            else:
                self.not_real.append(f"Block {m[1].upper()}")
        while m := self.take(r"b([1-9])"):
            (self.buildings if m[1] in "123" else self.not_real).append(f"B{m[1]}")
        for words, building in BUILDING_NAMES:
            if self.take(words):
                self.buildings.append(building)
        for words, code in TYPES:
            if self.take(words):
                self.types.append(code)
        for room in sorted(self.rooms_list, key=lambda r: -len(r["name"])):  # "Classroom 1" before "Class"
            if self.take(re.escape(room["name"].lower()) + "s?"):
                self.rooms += [r["id"] for r in self.rooms_list if r["name"] == room["name"]]
        if m := self.take(r"(?:room|rm|classroom) ?(\d+)"):
            same = [r["id"] for r in self.rooms_list if len(m[1]) == 3 and r["id"].endswith(f"-{m[1]}")]
            self.rooms += same
            if not same:
                self.not_real.append(m[0].strip().capitalize())
        if self.take("classrooms?"):
            self.rooms += [r["id"] for r in self.rooms_list if r["name"].startswith("Classroom")]
        # "the boilers in block B": all equipment of that type, in that building
        wanted = [a for a in self.assets_list if a["asset_type"] in self.types and not self.assets]
        self.type_assets = [a["id"] for a in wanted if not self.buildings or a["building_id"] in self.buildings]
        if self.rooms and self.buildings:  # "the plant room in block B"
            here = [r for r in self.rooms if r[:2] in self.buildings]
            self.rooms = here or self.rooms

    def find_topic(self):
        has = self.words.__and__
        if has(DOCUMENT):
            return "documents"
        if has(WHY):
            return "why"
        if has(QUALITY) and not has(CERTIFICATE - {"safe"}):
            return "quality"
        if "history" in self.words and has(HEAT | CO2 | PEOPLE | bag("sensor reading")):
            return "trend"
        if has(REPAIR) and not (has(ATTENTION) and not self.equipment()):
            return "repairs"
        if has(CERTIFICATE) or self.check:
            return "certificates"
        if has(ATTENTION):
            return "problems"
        if has(PEOPLE | CO2 | HEAT | bag("reading sensor condition comfortable")) or self.limit:
            return "rooms"
        if has({"open"}) and self.named():  # "is anything open on the lift"
            return "repairs"
        if has(EQUIPMENT) or self.types or (has({"many"}) and has({"room"})):
            return "equipment"
        if has({"room"}):
            return "rooms"
        return None

    def equipment(self):
        """The equipment that is meant, by its ID or by its type"""
        return list(dict.fromkeys(self.assets or self.type_assets))

    def named(self):
        return bool(self.rooms or self.assets or self.types or self.buildings)

    def borrow(self, earlier):
        """'And BLR-03?' has no topic, and 'why?' has no room. Take what is missing from the question before."""
        if self.topic is None:
            self.topic, self.check = earlier.topic, self.check or earlier.check
            self.words |= earlier.words
        if not self.named() and not self.not_real:
            for part in ("rooms", "assets", "buildings", "types", "type_assets"):
                setattr(self, part, getattr(earlier, part))


# ---------------------------------------------------------------
# STEP 2: THE ANSWERS. Each function returns (text, [(tool name, arguments, result)])
# ---------------------------------------------------------------
def table(titles, rows, right=()):
    line = "|".join("---:" if i in right else "---" for i in range(len(titles)))
    rows = ["|".join("–" if cell is None else str(cell).replace("|", "/") for cell in row) for row in rows]
    return "\n".join(f"|{row}|" for row in ("|".join(titles), line, *rows))


def run(tool, **arguments):
    return tool, arguments, getattr(tools, tool)(**arguments)


def about_rooms(q):
    step = run("room_conditions", at=q.at.isoformat() if q.at else None)
    result = step[2]
    if not result["found"]:
        status = tools.api("/twin/status")
        first, last = tools.day(status["history_start"]), tools.day(status["history_end"])
        return f"There are no sensor readings for that moment. Our data runs from {first} to {last}.", [step]
    rows = [dict(r, id=re.search(r"\((B\d-\d{3})\)$", r["room"])[1]) for r in result["all_rooms_hottest_first"]]
    wanted = [r for r in rows if (not q.rooms or r["id"] in q.rooms)
              and (q.rooms or not q.buildings or r["id"][:2] in q.buildings)]  # fmt: skip
    without = [q.room_name[r] for r in q.rooms if r not in {row["id"] for row in rows}]
    note = f"\n\nNo sensors, so no readings: {', '.join(without)}." if without else ""
    when = result["measured_at"]

    def line(r):
        people = "person" if r["people"] == 1 else "people"
        return f"**{r['room']}**: {show(r['temperature_c'], 1)} °C, CO₂ {show(r['co2_ppm'])} ppm, {show(r['people'])} {people}"

    def show(value, digits=0):
        return None if value is None else f"{value:.{digits}f}"

    if q.words & CO2:
        field, title = "co2_ppm", "CO₂"
    elif q.words & PEOPLE:
        field, title = "people", "number of people"
    else:
        field, title = "temperature_c", "temperature"
    measured = [r for r in wanted if r[field] is not None]
    if q.limit:
        words, fits, _ = q.limit
        measured = [r for r in measured if fits(r[field])]
        head = f"with a {title} {words}"
        if not measured:
            return f"No room {head}. Measured on {when}.{note}", [step]
    elif "empty" in q.words:
        measured, head = [r for r in measured if r["people"] == 0], "with nobody inside"
        if not measured:
            return f"No room is empty. Measured on {when}.{note}", [step]
    else:
        head = ""
        if not measured:
            return f"There are no readings for this.{note}", [step]
    if len(measured) == 1:
        return f"{line(measured[0])}.\n\nMeasured on {when}.{note}", [step]
    low = q.words & (LOWEST | bag("cold colder cool cooler")) or (q.limit and not q.limit[2])
    if "best" in q.words and field != "co2_ppm":  # "best room" could mean anything
        low = False
    measured.sort(key=lambda r: r[field], reverse=not low)
    if q.words & (HIGHEST | LOWEST) and not q.limit and "empty" not in q.words:
        top = [r for r in measured if r[field] == measured[0][field]]
        text = "\n".join(f"- {line(r)}" for r in top) if len(top) > 1 else f"{line(top[0])}."
        return f"The {'lowest' if low else 'highest'} {title}:\n\n{text}\n\nMeasured on {when}.{note}", [step]
    order = "lowest" if low else "highest"
    text = f"**{len(measured)} rooms{' ' + head if head else ''}**, {order} {title} first. Measured on {when}.\n\n"
    cells = [(r["room"], show(r["temperature_c"], 1), show(r["co2_ppm"]), show(r["people"])) for r in measured]
    return text + table(("Room", "Temp (°C)", "CO₂ (ppm)", "People"), cells, right=(1, 2, 3)) + note, [step]


def about_trend(q):
    return "I can show the sensors at one moment, not a history. The **Room** page has a chart of the last 24 hours.", []


def job_text(job):
    cost = f", £{job['cost_gbp']:,.2f}" if job["cost_gbp"] is not None else ""
    return f"{job['problem']} ({job['job']}, {job['contractor'] or 'contractor unknown'}{cost})"


def unfinished_text(jobs):
    return "\n".join(f"- {job_text(j)}: {j['status'].lower()}, raised {j['raised']}, {j['priority']}" for j in jobs)


def about_repairs(q):
    things = q.equipment() or q.rooms
    if not things:
        return all_open_jobs(q)
    parts, steps = [], []
    for thing in things:
        step = run("repair_history", name=thing)
        steps.append(step)
        result, name = step[2], q.room_name.get(thing, thing)
        if not result["found"]:
            parts.append(f"**{name}** has no repair jobs on record.")
            continue
        last, unfinished = result["last_completed_job"], result["unfinished_jobs"]
        done = (
            f"The last completed job on **{name}** was on **{last['completed']}**: {job_text(last)}."
            if last
            else f"**{name}** has no completed job on record."
        )
        todo = f"Not finished yet:\n{unfinished_text(unfinished)}" if unfinished else "Nothing is unfinished."
        first, second = (todo, done) if q.words & bag("open unfinished still") else (done, todo)
        if first is todo:
            first = f"**{name}**. {todo}"
        text = f"{first}\n\n{second}"
        if "history" in q.words and result["earlier_completed_jobs"]:
            earlier = "\n".join(f"- {j['completed']}: {job_text(j)}" for j in result["earlier_completed_jobs"])
            text += f"\n\nBefore that ({result['total_jobs_on_record']} jobs on record in total):\n{earlier}"
        parts.append(text)
    return "\n\n".join(parts), steps


def all_open_jobs(q):
    """The unfinished jobs of the whole campus or of one building"""
    building_of = {x["id"]: x["building_id"] for x in q.assets_list + q.rooms_list}
    jobs = [j for status in ("Open", "On Hold") for j in tools.api("/work-orders", status=status)
            if not q.buildings or building_of.get(j["asset_id"] or j["room_id"]) in q.buildings]  # fmt: skip
    jobs.sort(key=lambda j: j["raised"] or "")
    where = f" in {' and '.join(q.buildings)}" if q.buildings else ""
    result = {"found": bool(jobs), "sources": [tools.source("CAFM work orders", "/work-orders")]}
    step = ("open_repair_jobs", {"buildings": q.buildings}, result)
    if not jobs:
        return f"No repair job is unfinished{where}.", [step]
    lines = [tools.job_line(j) for j in jobs]
    cells = [(j["raised"], j["for"], j["problem"], j["priority"], j["status"], j["job"]) for j in lines]
    note = " Our data has no due dates for jobs, so I cannot say which are late." if "overdue" in q.words else ""
    if not q.words & bag("open unfinished still overdue"):
        note = " For finished jobs, name one room or one piece of equipment."
    text = f"**{len(jobs)} repair jobs are not finished{where}**, oldest first.{note}\n\n"
    return text + table(("Raised", "For", "Problem", "Priority", "Status", "Job"), cells), [step]


def about_why(q):
    things = q.rooms + q.equipment() or q.buildings
    if not things:
        return None
    parts, steps = [], []
    for thing in things:
        step = run("explain_alert", name=thing)
        steps.append(step)
        name = q.room_name.get(thing, thing)
        if not step[2]["found"]:
            parts.append(f"**{name}** has no open alerts, so there is no known fault to explain.")
            continue
        for alert in step[2]["open_alerts"][:1] if thing in q.rooms else step[2]["open_alerts"]:
            text = f"**{name}**: {alert['alert']} ({alert['from']} to {alert['to']})."
            if alert["most_likely_cause"]:
                text += f"\n\n**Probable cause:** {alert['most_likely_cause'][0]}"
            if alert["evidence"]:
                text += "\n\n**Evidence:**\n" + "\n".join(f"- {e}" for e in alert["evidence"])
            if alert["wasted_cost_gbp"]:
                text += f"\n\nWasted energy: about £{alert['wasted_cost_gbp']:,.2f}."
            parts.append(text)
    return "\n\n".join(parts) + "\n\nThis is a suspicion, not proof. A person must inspect it.", steps


def without_double_name(line):
    """'B2-202: B2-202 was warm' -> 'B2-202 was warm'"""
    name, _, text = line.partition(": ")
    return text if text.startswith(name) else line


def about_problems(q):
    things = q.rooms + q.equipment()
    if things:
        steps = [run(name, name=thing) for thing in things for name in ("explain_alert", "repair_history")]
        parts = []
        for thing, alert, jobs in zip(things, steps[::2], steps[1::2], strict=True):
            lines = [f"- Alert: {a['alert']}" for a in alert[2].get("open_alerts", [])]
            lines += [f"- Unfinished job: {job_text(j)}" for j in jobs[2].get("unfinished_jobs", [])]
            parts.append(f"**{q.room_name.get(thing, thing)}**\n" + ("\n".join(lines) or "- No open alerts or jobs."))
        return "\n\n".join(parts), steps
    parts, steps = [], []
    for building in dict.fromkeys(q.buildings) or [None]:
        step = run("what_needs_attention", building=building)
        steps.append(step)
        result, counts = step[2], step[2]["counts"]
        where = f" in {building}" if building else ""
        jobs = result["urgent_jobs_oldest_first"]
        more = counts["urgent_unfinished_jobs"] - len(jobs)
        parts.append(
            f"**{counts['serious_alerts']} serious alerts, {counts['safety_checks_overdue_or_missing']} safety checks "
            f"overdue or missing, and {counts['urgent_unfinished_jobs']} urgent unfinished jobs{where}.**"
        )
        for title, lines in (("Alerts", [without_double_name(a) for a in result["alerts"]]), ("Safety checks", result["safety_checks"]),
                             ("Urgent jobs, oldest first", jobs)):  # fmt: skip
            if lines:
                parts.append(f"**{title}**\n" + "\n".join(f"- {line}" for line in lines))
        if more > 0:
            parts[-1] += f"\n- and {more} more"
    return "\n\n".join(parts), steps


def about_certificates(q):
    if q.rooms and not (q.equipment() or q.buildings):
        return "Safety checks belong to a building or a piece of equipment, not to a room. Name one of those.", []
    statuses = [status for status, words in (
        ("overdue", "overdue expired"), ("missing", "missing"), ("due_soon", "expiring"), ("in_date", "valid"),
    ) if q.words & bag(words)]  # fmt: skip
    # "Is the gas check in block B valid?" must also show it when it is NOT valid
    things = q.equipment() or list(dict.fromkeys(q.buildings))
    if things or q.check:
        statuses = [s for s in statuses if s in ("overdue", "missing")] if len(things) != 1 or not q.equipment() else []
    steps, lines = [], []
    for thing in things or [None]:
        for status in statuses or [None]:
            arguments = {"name": thing, "check": q.check[0] if q.check else None, "status": status}
            step = run("safety_certificates", **{k: v for k, v in arguments.items() if v})
            steps.append(step)
            lines += step[2].get("checks", [])
    lines = list(dict.fromkeys(lines))
    what = " or ".join(s.replace("_", " ") for s in statuses)
    if not lines:
        return f"No safety check on record matches this{f' ({what})' if what else ''}.", steps
    head = f"**{len(lines)} safety check{'s' if len(lines) > 1 else ''}{f' {what}' if what else ''}**"
    text = head + "\n" + "\n".join("- " + re.sub(r"^(\S+)", r"**\1**", line) for line in lines)
    if q.words & {"safe"}:
        text += "\n\nI only know what the certificates say. A person must decide if it is safe."
    return text, steps


def about_quality(q):
    parts, steps = [], []
    for building in dict.fromkeys(q.buildings) or [None]:
        step = run("data_quality", building=building)
        steps.append(step)
        if not step[2]["found"]:
            return "There is no data quality report yet.", steps
        parts += [f"- **{name}**: {score} out of 100" for name, score in step[2]["score_out_of_100"].items()]
        parts += [f"  - Weak point, {check}" for check in step[2]["weakest_checks"][:3]]
    return "The data quality score, worst building first:\n" + "\n".join(parts), steps


def about_equipment(q):
    if q.rooms and "where" in q.words:
        names = {b["id"]: b["name"] for b in tools.api("/buildings")}
        text = "\n".join(f"- **{q.room_name[r]}** is in {names[r[:2]]}" for r in q.rooms)
        return text, [("rooms", {}, {"found": True, "sources": [tools.source("Room list, from the BIM model", "/rooms")]})]
    if "room" in q.words and not (q.types or q.assets or q.words & {"equipment", "asset"}):
        rooms = [r for r in q.rooms_list if not q.buildings or r["building_id"] in q.buildings]
        text = f"**{len(rooms)} rooms**\n" + "\n".join(f"- {r['name']} ({r['id']})" for r in rooms)
        return text, [("rooms", {}, {"found": True, "sources": [tools.source("Room list, from the BIM model", "/rooms")]})]
    step = run("list_equipment")
    lines = step[2]["equipment"]
    if q.assets or q.types:
        lines = [x for x in lines if x.split(":")[0] in q.equipment()]
    elif q.rooms:
        lines = [x for x in lines if any(f"room {r} " in x for r in q.rooms)]
    elif q.buildings:
        lines = [x for x in lines if any(f"room {b}-" in x for b in q.buildings)]
    if not lines:
        return "The asset register has no equipment like that there.", [step]
    if len(lines) == 1:
        return f"**1 item:** {lines[0]}.", [step]
    return f"**{len(lines)} items**\n" + "\n".join("- " + re.sub(r"^(\S+):", r"**\1**:", x) for x in lines), [step]


def about_documents(q):
    """Every PDF of ours has lines such as 'Engineer: Mary Hughes', so we can read them without AI."""
    things = q.equipment() or q.buildings
    if not things and not q.check:
        return None
    pages = json.loads(doc_words.PAGES.read_text(encoding="utf-8"))
    technical = q.words & bag("make model manufacturer made brand manual serial")
    title = "O&M MANUAL" if technical else q.check[1] if q.check else ""
    kinds = {t.split("-")[0] for t in things}

    def fits(page):
        about_it = any(re.search(rf"\b{t}\b(?!-)", page["about"]) for t in things)
        for_all = "(all blocks)" in page["text"] and any(f"{k}-" in page["about"] for k in kinds)
        return page["text"].startswith(title) and (not things or about_it or for_all)

    found = [p for p in pages if fits(p)]
    sources = [tools.pdf(p["file"]) for p in found]
    step = ("search_documents", {"about": things}, {"found": bool(found), "sources": sources})
    if not found:
        return f"I don't know. No PDF of ours says this about {', '.join(things) or 'it'}.", [step]
    parts = []
    for page in found:
        facts = dict(line.split(": ", 1) for line in page["text"].splitlines() if ": " in line)
        names = ["Equipment / Area", "Issued by", "Engineer", "Certificate No", "Date of inspection"]
        if q.words & {"engineer"}:
            names.insert(0, "Engineer")
        lines = [f"  - {n}: {facts[n]}" for n in dict.fromkeys(names) if n in facts]
        parts.append(f"- **{page['file']}** ({page['text'].splitlines()[0]})\n" + "\n".join(lines))
    missing = set(things) and technical and " The equipment line names the make, if the PDF has it." or ""
    return f"This is written in our PDFs.{missing}\n" + "\n".join(parts), [step]


TOPICS = {
    "rooms": about_rooms, "trend": about_trend, "repairs": about_repairs, "why": about_why, "problems": about_problems,
    "certificates": about_certificates, "quality": about_quality, "equipment": about_equipment,
    "documents": about_documents,
}  # fmt: skip


# ---------------------------------------------------------------
# STEP 3: PUT IT TOGETHER
# ---------------------------------------------------------------
def reply(text, steps=(), understood=True):
    """The same form as ask.ask(), so that the page can show both in the same way"""
    sources = []
    for _, _, result in steps:
        sources += [s for s in result.get("sources", []) if s not in sources]
    return {
        "answer": text,
        "steps": [{"tool": name, "arguments": arguments, "result": result} for name, arguments, result in steps],
        "sources": sources,
        "unproven": [],  # nothing can be invented here: every fact is copied from a tool
        "mixed": [],
        "understood": understood,
    }


def help_text(start):
    return f"{start}\n\nYou can ask me, for example:\n" + "\n".join(f"- {e}" for e in EXAMPLES)


def answer(question, history=(), at=None):
    """Answer one question without AI. "understood" is False when we could not."""
    q = Question(question, at)
    if not q.can_change:
        return reply("I can't do that. I can only read the data, never change it. A person must do it.")
    if q.not_real:
        return reply(f"**{', '.join(dict.fromkeys(q.not_real))}** was not found. Nothing on this campus has that name.")
    if q.unknown:
        words = ", ".join(f"“{w}”" for w in dict.fromkeys(q.unknown))
        return reply(
            help_text(f"Sorry, I can't answer that. I don't know what this means here: {words}."), understood=False
        )
    # A question that is not complete ("And BLR-03?") continues the one before
    short = q.topic is None or (q.topic in ("why", "documents") and not q.named())
    before = next((m["content"] for m in reversed(history) if m["role"] == "user"), None)
    if short and before and (q.named() or q.topic):
        earlier = Question(before, at)
        if not earlier.unknown and not earlier.not_real:
            q.borrow(earlier)
    if q.topic is None and (q.rooms or q.equipment()):
        q.topic = "rooms" if q.rooms else "repairs"
    if q.topic is None and q.buildings:
        q.topic = "problems"
    if q.topic is None:
        known = bool(q.words & ABOUT) or "you" in q.words
        return reply(help_text("Hello! I look facts up in the data of this campus, without AI." if known
                               else "Sorry, I did not understand the question."), understood=known)  # fmt: skip
    if q.dated and q.topic != "rooms":
        return reply(
            help_text("Sorry, I can use a date only for the room sensors, not for this question."), understood=False
        )
    result = TOPICS[q.topic](q)
    if result is None:
        return reply("Which room, equipment or building do you mean? Please ask again with its name.", understood=False)
    return reply(*result)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Type a question, for example:  uv run python src/quick_answers.py "Which room is the hottest?"')
    result = answer(" ".join(sys.argv[1:]), at=datetime.fromisoformat("2026-03-18T11:00:00+00:00"))
    print(f"\n{result['answer']}\n")
    for s in result["sources"]:
        print(f"  Source: {s['label']}")
