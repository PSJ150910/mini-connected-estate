"""Save real answers of the local AI model, for the public website (Module 10).

Free hosting has no graphics card, so the website cannot run the model. It shows these saved answers instead.
Run it again when the data or the model changes. Needs the API and Ollama running:

    uv run python src/save_answers.py

Then READ every answer and compare it with the dashboard before you publish. The program checks that each date
is in our data, but not that it belongs to the right asset. (Asked for all 10 overdue certificates at once, the
model gave Block C the date of Block A. That is why the question here is a smaller one.)
"""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from ask import MODEL, ask

QUESTIONS = [
    "Which assets need attention?",
    "When was AHU-02 last serviced?",
    "Why is the Library too hot?",
    "Which gas safety checks are overdue?",
    "What make are the boilers?",
    "When was AHU-99 last serviced?",  # does not exist: shows that it does not invent an answer
]
SAVED = Path(__file__).resolve().parent.parent / "dashboard" / "saved_answers.json"
MOMENT = datetime(2026, 3, 18, 11, 0, tzinfo=UTC)  # the moment the dashboard opens with

if __name__ == "__main__":
    answers = []
    for question in QUESTIONS:
        result = ask(question, at=MOMENT)
        print(f"\n{question}\n  {result['answer']}")
        if result["unproven"]:
            sys.exit(f"Not saved: {result['unproven']} is not in our data. Run it again.")
        answers.append(
            {
                "question": question,
                "content": result["answer"],
                "steps": [step["tool"] for step in result["steps"]],
                "sources": result["sources"],
            }
        )
    saved = {"saved_on": date.today().isoformat(), "model": MODEL, "answers": answers}
    SAVED.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved {len(answers)} answers in {SAVED}")
