"""DIFFERENT WORDS, SAME MEANING, for the quick answers (Module 10).

People say "cafeteria", our data says "canteen". Left is the word that src/quick_answers.py knows, right are other
ways to say it, separated by commas. Is a word missing? Add it here, no other code has to change.
A word may stand only once on the right side. Longer phrases are replaced first ("out of date" before "date").
"""

SAME = {
    # rooms and buildings
    "canteen": "cafeteria, cafe, dining hall, dining room, lunch room, lunchroom, mess, food court",
    "main hall": "assembly hall, hall, auditorium",
    "it suite": "computer room, computer lab, it room, it lab, ict room, ict suite",
    "science lab": "science laboratory, laboratory, lab, science room",
    "library": "book room",
    "staff room": "staffroom, teachers room, teacher room, faculty room",
    "head office": "principal office, principals office, headmaster office, head teacher office, headteacher office, "
                   "main office",
    "reception": "front desk, front office, lobby, entrance, foyer, welcome desk",
    "prep room": "preparation room",
    "plant room": "plantroom, boiler room, mechanical room, machine room",
    "classroom": "class room, class, lecture room",
    "block": "blk, wing",
    "building": "bldg",
    "campus": "premises, property, institution, college",
    # equipment
    "ahu": "air handling unit, air handler, air conditioning unit, air conditioner, air conditioning, aircon, ac unit, "
           "ventilation unit, hvac unit, hvac",
    "boiler": "heating system, heating unit, furnace",
    "calorifier": "water heater, geyser, hot water tank, hot water cylinder",
    "distribution board": "electrical panel, electric panel, electricity panel, switchboard, db board, "
                          "electrical board, consumer unit, breaker panel",
    "fire alarm panel": "fire alarm system, fire detection system, smoke alarm, smoke detector, fire alarm",
    "lift": "elevator",
    "meter": "energy meter, power meter",
    "solar": "pv panel, photovoltaic, photovoltaics",
    "equipment": "machine, machinery, plant, device, appliance",
    # room sensors
    "temperature": "temp, temps, thermal",
    "hot": "overheated, overheating, boiling, heated",
    "hottest": "most hot, most warm",
    "coldest": "most cold, most cool, chilliest",
    "cold": "chilly, freezing",
    "co2": "carbon dioxide, air quality, fresh air, co₂",
    "stuffy": "smelly, suffocating",
    "people": "persons, occupants, occupant, pupils, pupil, kids, children, humans, crowd, headcount, head count, how full",
    "busiest": "most crowded, fullest, most occupied, most busy",
    "empty": "vacant, unoccupied, unused, nobody, no one, free",
    "reading": "measurement, value, sensor data",
    "sensor": "detector, probe",
    "above": "greater than, higher than, hotter than, warmer than, bigger than, exceeding, exceeds",
    "below": "lesser than, less than, lower than, colder than, cooler than, smaller than, fewer than",
    # repairs
    "serviced": "maintained, overhauled, attended",
    "service": "servicing, upkeep, tune up",
    "repair": "mend, mended, repairing, complaint, breakdown",
    "job": "work order, workorder, task, ticket, repair request, works order",
    "unfinished": "pending, incomplete, outstanding, ongoing, in progress, not finished, not completed, not done, "
                  "not closed, unresolved, uncompleted, remaining",
    "completed": "done, closed, resolved",
    "contractor": "vendor, repair company, technician, mechanic, plumber, electrician",
    "cost": "price, expense, charge, bill, amount",
    "history": "past record, track record, log",
    # problems and causes
    "attention": "to do, critical, important, serious, everything ok, everything fine, everything okay, all good",
    "urgent": "emergency, asap, immediate, immediately",
    "problem": "trouble, defect, not working, out of order, out of service, working, works, concern, damage, damaged, "
               "malfunction, malfunctioning, not ok, health",
    "alert": "alarm, notification, warnings, no data",
    "why": "how come, what happened, root cause, reasons, what caused",
    # safety certificates
    "certificate": "cert, certs, certificat, licence, license, permit",
    "compliance": "compliant, statutory, regulation, regulatory, legally, law",
    "overdue": "out of date, outdated, lapsed, past due, ran out, run out, not valid, invalid, expired",
    "missing": "not available, unavailable, lacking, absent, not on file",
    "expiring": "expire soon, expires soon, expiring soon, due soon, coming up, upcoming, about to expire",
    "valid": "up to date, current certificate",
    "inspection": "examination, audit, examined, tested, test",
    "gas": "gas safety, gas safe",
    "fire risk": "fire safety",
    "eicr": "electrical safety, electric safety, electrical test, wiring test",
    "legionella": "water safety, water hygiene, legionnaires",
    "emergency lighting": "emergency lamp, emergency lamps, exit light, exit lights",
    # data quality and documents
    "trust": "rely, depend on, trusted",
    "quality": "accuracy, reliability, correctness, dependable",
    "accurate": "correct",
    "manual": "handbook, user guide, instructions, datasheet",
    "make": "maker, manufactured, company name",
    "document": "paper, paperwork, file, files",
    "engineer": "inspector, surveyor, assessor",
    "issued": "signed, certified",
    # small words
    "show": "display, provide, present me, fetch, pull up, view, print, share, send me, bring up, explore, gimme",
    "list": "enlist, listing, names, name",
    "how many": "count of, number of, no of, count, total number of, quantity of",
    "where": "whereabouts, which floor, which place, situated",
    "hello": "good morning, good afternoon, good evening, greetings, namaste, hii, helo",
    "professional": "neat, clean, nicely, proper, detailed, clear, clearly, simple, tabular, organised, organized",
    "now": "at present, presently, at the moment, right away, as of now",
    "please": "pls, plz, sir, madam, bro, dear, friend",
}  # fmt: skip

WORDS = {other.strip(): ours for ours, others in SAME.items() for other in others.split(",") if other.strip()}
WORDS |= {ours: ours for ours in SAME}  # so that "fire alarm panel" is not read as "alarm" plus two other words
