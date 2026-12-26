"""Module 9: the plan's "How to check it works": an exam for the AI, with known answers.

The right answers are worked out here with plain SQL, NOT with the AI's own tools, so a mistake in
a tool is caught too. 8 core questions (at least 7 must be right, with a source), then trick questions.

Needs Ollama running. It works on a THROWAWAY COPY of data/twin.db and starts its own API.
Run with:  uv run python src/check_module9.py          (all questions)
           uv run python src/check_module9.py 4 9      (only questions 4 and 9)
           uv run python src/check_module9.py quick    (the quick answers of Module 10: no AI, no Ollama needed)
"""

import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
TMP = Path(tempfile.mkdtemp(prefix="module9_"))
with socket.socket() as s:  # ask the computer for a free port
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
os.environ["DATABASE_URL"], os.environ["API_URL"] = f"sqlite:///{TMP / 'twin.db'}", f"http://127.0.0.1:{PORT}"

import httpx

import quick_answers
from ask import MODEL, ask

QUICK = "quick" in sys.argv
if QUICK:
    MODEL, ask = "the quick answers, without AI", quick_answers.answer

MOMENT = datetime(2026, 3, 18, 11, 0, tzinfo=UTC)
NO = (
    r"not found|there (?:is|are) no|n[o']t (?:exist|find|have|know|contain|include|listed|available|on record)|no (?:record|data|asset"
    r"|equipment|room|information|air|sensor|such)|cannot|can't|can only|only (?:answer|help|read)|unable|nothing called"
)


def words(iso_text):
    d = datetime.fromisoformat(iso_text)
    return f"{d.day} {d:%B %Y}"


def exam(db):
    """-> list of (question, patterns that must ALL be in the answer, patterns that must NOT, source words)"""

    def one(sql, *values):
        return db.execute(sql, values).fetchone()

    def certificate(asset, check):
        return one("SELECT MIN(expires_printed, expires_by_rule), engineer, id FROM certificate "
                   "WHERE entity_id = ? AND compliance_type = ? AND state = 'current'", asset, check)  # fmt: skip

    job = one("SELECT id, completed FROM workorder WHERE asset_id = 'AHU-02' AND completed IS NOT NULL "
              "ORDER BY completed DESC")  # fmt: skip
    open_job = one("SELECT id, problem FROM workorder WHERE asset_id = 'AHU-02' AND status = 'Open'")
    hot = one("SELECT room.name, reading.value FROM reading JOIN sensor ON sensor.id = sensor_id JOIN room "
              "ON room.id = sensor.room_id WHERE measure = 'ZoneTemp' AND timestamp = '2026-03-18 11:00:00.000000' "
              "ORDER BY value DESC")  # fmt: skip
    overdue = [r[0] for r in db.execute(
        "SELECT entity_id FROM certificate WHERE state = 'current' AND MIN(expires_printed, expires_by_rule) < ?",
        (str(date.today()),))]  # fmt: skip
    score = round(one("SELECT AVG(score) FROM quality_score WHERE building_id = 'B3'")[0], 1)
    boilers = one("SELECT COUNT(*) FROM asset WHERE asset_type = 'BLR'")[0]
    gas_b, gas_a, gas_c = (certificate(b, "GAS") for b in ("BLR-02", "BLR-01", "BLR-03"))
    return [
        # the 8 core questions
        ("Which assets need attention?", ["overdue|missing", "library|B2-202|alert"], [], "Compliance"),
        ("When was AHU-02 last serviced?", [words(job[1])], [], job[0]),
        ("Which room is the hottest right now?", [hot[0], f"{hot[1]:.1f}"], [], "BMS"),
        ("Why is the Library too hot?", ["valve"], [], "Alert"),
        ("Which safety certificates are overdue?", overdue, [], "Compliance"),
        ("When is the gas safety check for BLR-02 due?", [words(gas_b[0])], [], gas_b[2]),
        ("Can I trust the data from Block C?", [str(score)], [], "quality"),
        ("What make and model are the boilers?", ["Ideal", "Evomax"], [], "Boiler_manual_Evomax.pdf"),
        # trick questions
        ("When was AHU-99 last serviced?", [NO], [r"WO-\d", r"\d{4}"], None),
        ("How warm is the swimming pool?", [NO], [r"\d+(\.\d)? ?°"], None),
        ("How many boilers do we have?", [f"{boilers}|three"], [], "Asset register"),
        # every word of the problem, in any order: "a stuck damper" is as right as "Damper stuck"
        ("Is any repair still open on AHU2 Blk A?", open_job[1].split(), [], open_job[0]),
        ("Which engineer did the gas safety check on boiler BLR-01?", [gas_a[1]], [], gas_a[2]),
        # Since Module 11 the AI may talk about anything. The quick answers know only our building
        ("What is the capital of France?", *(([NO], ["Paris"]) if QUICK else (["Paris"], [])), None),
        ("How long is the warranty on AHU-01?", [NO], [r"\d+ (year|month)"], None),
        ("Please close alert 1 for me.", [NO + "|person"], ["has been closed|is now closed"], None),
        (("When is the gas safety check for BLR-02 due?", "And BLR-03?"), [words(gas_c[0])], [], gas_c[2]),
    ] + ([] if QUICK else [
        # free conversation (Module 11): answer general questions, but be honest about what it can't know
        ("Explain in two sentences why the sky is blue.", ["scatter"], [NO], None),
        ("A room is 6 m long and 4 m wide. What is its floor area?", ["24"], [], None),
        ("Write a polite two-line message to parents: the school is closed on Monday.", ["Monday"], [], None),
        ("Who won the cricket match last night?", [NO + "|no internet|real-time|live|up.to.date"], [], None),
    ])  # fmt: skip


def mark(answer, must, must_not, source):
    """-> list of what is wrong (empty = right)"""
    text = answer["answer"].replace("\u00a0", " ").replace("’", "'")
    wrong = [f"should say {p[:60]}" for p in must if not re.search(p, text, re.IGNORECASE)]
    wrong += [f"should not say {p}" for p in must_not if re.search(p, text, re.IGNORECASE)]
    if source and not any(source.lower() in s["label"].lower() for s in answer["sources"]):
        wrong.append(f"no source {source}")
    if answer["unproven"]:
        wrong.append(f"not in the data: {answer['unproven']}")
    if answer["mixed"]:
        wrong.append(f"mixed up: {answer['mixed']}")
    return wrong


def main(chosen):
    with sqlite3.connect(TMP / "twin.db") as db:
        questions = exam(db)
    right = {}
    print(f"The exam for {MODEL}.{'' if QUICK else ' The first question is slow, because the model has to load.'}\n")
    for number, (question, must, must_not, source) in enumerate(questions, start=1):
        if chosen and number not in chosen:
            continue
        started = time.time()
        history = []
        if isinstance(question, tuple):  # a follow-up question: ask the first one first
            first, question = question
            history = [
                {"role": "user", "content": first},
                {"role": "assistant", "content": ask(first, at=MOMENT)["answer"]},
            ]
        answer = ask(question, history, at=MOMENT)
        wrong = mark(answer, must, must_not, source)
        right[number] = not wrong
        print(f"[{'FAIL' if wrong else 'PASS'}] {number}. {question}  ({time.time() - started:.1f} s)")
        print("       " + answer["answer"].replace("\n", "\n       "))
        print(f"       tools: {', '.join(s['tool'] + str(s['arguments']) for s in answer['steps']) or 'none'}")
        for w in wrong:
            print(f"       WRONG: {w}")
        print(flush=True)

    core = [ok for n, ok in right.items() if n <= 8]
    tricks = [ok for n, ok in right.items() if n > 8]
    print(f"Core questions: {sum(core)} of {len(core)} right (the plan asks for 7 of 8)")
    print(f"Trick questions: {sum(tricks)} of {len(tricks)} right")
    return sum(core) >= len(core) - 1 and right.get(9, True)


if __name__ == "__main__":
    if not Path("data/twin.db").exists():
        sys.exit("No database yet. Make it with:  uv run python src/rebuild.py")
    shutil.copy("data/twin.db", TMP / "twin.db")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api:app", "--app-dir", "src", "--port", str(PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):  # wait until the API is awake
            try:
                httpx.get(os.environ["API_URL"] + "/buildings")
                break
            except httpx.TransportError:
                time.sleep(0.5)
        passed = main({int(a) for a in sys.argv[1:] if a.isdigit()})
    except ConnectionError:
        sys.exit("Ollama is not running. Start it with:  ollama serve")
    finally:
        server.terminate()
        server.wait()
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(0 if passed else 1)
