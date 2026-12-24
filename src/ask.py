"""ASK THE BUILDING: a question in plain English -> an answer from our own data, with its sources.

How it works (this loop is what people call an "AI agent"):
  1. We send the question and the list of tools to a local AI model (Ollama).
  2. The model does not answer yet. It says "please call repair_history(name='AHU-02')".
  3. WE run that function (src/twin_tools.py), and send the facts back.
  4. The model writes the answer from those facts. We add the sources ourselves, so they can't be invented.

Needs the API running, and Ollama. Then:
    uv run python src/ask.py "When was AHU-02 last serviced?"
"""

import inspect
import json
import os
import re
import sys
from datetime import date, datetime
from typing import Literal, get_args, get_origin, get_type_hints

import ollama
from ollama._utils import convert_function_to_tool

from twin_tools import TOOLS

MODEL = os.environ.get("TWIN_MODEL", "qwen3.5:4b")
MAX_ROUNDS = 5  # stop a confused model from calling tools for ever
BY_NAME = {tool.__name__: tool for tool in TOOLS}


def choices(tool):
    """The arguments that accept only certain words: {"status": ("overdue", "missing", ...)}"""
    found = {}
    for argument, hint in get_type_hints(tool).items():
        for part in (hint, *get_args(hint)):
            if get_origin(part) is Literal:
                found[argument] = get_args(part)
    return found


def menu_card(tool):
    """Describe one tool to the model: its name, its text and its arguments with the allowed words."""
    card = convert_function_to_tool(tool)
    for argument, allowed in choices(tool).items():
        card.function.parameters.properties[argument].enum = list(allowed)
    return card


MENU = [menu_card(tool) for tool in TOOLS]

RULES = """You are the assistant of Greenfield Academy, a small school campus. You help the facilities manager.
Buildings: B1 = Block A - Teaching, B2 = Block B - Science and Library, B3 = Block C - Admin and Staff.

Rules:
- Every fact about the campus must come from a tool result in this conversation. Always call a tool first.
- If a tool says found is false, say clearly that it was not found. Offer the options if there are any. Never use a similar item instead.
- If the tool result does not contain what was asked, say "I don't know" and what is missing. Never guess.
- A cause of an alert is a suspicion, not proof. Say "probably" and suggest what to inspect.
- You can only read. If asked to change, close, book or order something, say you can't and that a person must do it.
- If the question is not about this campus, say you can only answer questions about the campus.
- If the user asks about you, this chat or its links, no tool is needed. Explain: you are a small AI model on this computer that looks facts up in the campus data. The links under an answer open the dashboard page or the PDF the facts came from. You can't see the user's screen.
- Copy IDs, dates and numbers exactly as the tool gives them.
- Answer first, in simple English, in one to four short sentences. Use a short list only for several items. No tables.
"""


def system_prompt(at):
    seen = f"{at.day} {at:%B %Y, %H:%M} UTC" if at else "live, or the last recorded moment"
    today = date.today()
    return (
        f"{RULES}\nToday is {today.day} {today:%B %Y}. Room sensors are shown for this moment: {seen}. "
        "Treat that moment as 'now' for room temperatures."
    )


# ---------------------------------------------------------------
# CHECK THE ANSWER: is every ID and date in it really in the facts?
# ---------------------------------------------------------------
FACT = re.compile(
    r"\b(?:WO-\d+|(?:AHU|BLR|CAL|DB|FAP|LIFT|MTR|PV)-\d+|B\d-\d{3}|\d{1,2} (?:January|February|March|April|May"
    r"|June|July|August|September|October|November|December) \d{4})\b"
)


def unproven(answer, evidence):
    """IDs and dates that the model wrote but that are in none of the facts it was given."""
    return sorted(set(FACT.findall(answer)) - set(FACT.findall(evidence)))


def choose_sources(steps, answer):
    """The sources come from the tools, not from the model. Document search returns 3 PDFs:
    keep only those the answer names, when it names any."""
    chosen = []
    for step in steps:
        sources = step["result"].get("sources", [])
        if step["tool"] == "search_documents":
            sources = [s for s in sources if s["path"].split("/")[-1] in answer] or sources
        chosen += [s for s in sources if s not in chosen]
    return chosen


# ---------------------------------------------------------------
# THE LOOP
# ---------------------------------------------------------------
def run_tool(name, arguments, at):
    """Run one tool. Mistakes by the model become a message it can read and learn from."""
    if name not in BY_NAME:
        return {"found": False, "message": f"There is no tool called {name}.", "sources": []}
    arguments = dict(arguments)
    for argument, allowed in choices(BY_NAME[name]).items():
        value = str(arguments.get(argument, "")).upper()
        if value and value not in [a.upper() for a in allowed]:
            # "BLR boiler" contains the allowed word BLR. If nothing fits, tell the model the choices.
            match = [a for a in allowed if re.search(rf"\b{a.upper()}\b", value)]
            if len(match) != 1:
                message = f"{argument} must be one of: {', '.join(allowed)}"
                return {"found": False, "message": f"Wrong arguments: {message}. Call again.", "sources": []}
            arguments[argument] = match[0]
        elif value:
            arguments[argument] = next(a for a in allowed if a.upper() == value)
    if name == "room_conditions" and not arguments.get("at") and at:
        arguments = {**arguments, "at": at.isoformat()}
    try:
        inspect.signature(BY_NAME[name]).bind(**arguments)
    except TypeError as error:  # wrong or missing argument
        return {"found": False, "message": f"Wrong arguments: {error}", "sources": []}
    return BY_NAME[name](**arguments)


def ask(question, history=(), at=None, model=MODEL, on_step=None):
    """Answer one question.

    history = earlier [{"role": "user" or "assistant", "content": ...}], so "and AHU-03?" works.
    at      = the moment the dashboard shows. on_step(tool, arguments) is called before each tool runs.
    """
    talk = [{"role": "system", "content": system_prompt(at)}, *history, {"role": "user", "content": question}]
    steps = []
    for round_number in range(MAX_ROUNDS + 1):
        reply = ollama.chat(
            model=model,
            messages=talk,
            tools=MENU if round_number < MAX_ROUNDS else None,  # last round: answer with what you have
            think=False,
            options={"temperature": 0, "num_ctx": 16384},
            keep_alive="30m",
        ).message
        if not reply.tool_calls:
            break
        talk.append(reply)
        for call in reply.tool_calls:
            name = call.function.name
            arguments = {k: v for k, v in (call.function.arguments or {}).items() if v not in (None, "")}
            if on_step:
                on_step(name, arguments)
            result = run_tool(name, arguments, at)
            steps.append({"tool": name, "arguments": arguments, "result": result})
            facts = {k: v for k, v in result.items() if k != "sources"}
            talk.append({"role": "tool", "tool_name": name, "content": json.dumps(facts, ensure_ascii=False)})

    answer = (reply.content or "").strip() or "I could not find an answer. Please ask in another way."
    evidence = " ".join(str(m["content"]) for m in talk if isinstance(m, dict))
    return {
        "answer": answer,
        "steps": steps,
        "sources": choose_sources(steps, answer),
        "unproven": unproven(answer, evidence),
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Type a question, for example:  uv run python src/ask.py "When was AHU-02 last serviced?"')
    result = ask(
        " ".join(sys.argv[1:]),
        at=datetime.fromisoformat("2026-03-18T11:00:00+00:00"),
        on_step=lambda tool, arguments: print(f"  ... {tool}({arguments})"),
    )
    print(f"\n{result['answer']}\n")
    for s in result["sources"]:
        print(f"  Source: {s['label']}")
    if result["unproven"]:
        print(f"  WARNING, not in the data: {', '.join(result['unproven'])}")
