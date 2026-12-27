"""Ask the building: talk freely with an AI, or ask about our own data, with sources (Modules 9, 10 and 11).

Who answers?
  1. My own AI model, when it can be reached: on this computer, or on my PC through src/home_ai.py. It can talk
     about anything, and it looks up facts about the campus with the tools of Module 9.
  2. Otherwise normal code without AI (src/quick_answers.py). It knows only our building, but it always works.
     Under its answer is a button to ask a borrowed AI model, if the website has a key for one.
  3. If that fails too, answers that were saved earlier are shown.
You can type, dictate or talk (dashboard/voice).
"""

import json
import sys
import time
from pathlib import Path

import httpx
import ollama
import streamlit as st
import ui
from api_client import PUBLIC_API_URL, document_url
from fair_use import LONGEST_QUESTION, VISITOR_LIMIT, FairUse
from voice import chat_bar

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import cloud_model
import home_model
import quick_answers
import twin_tools
from ask import MODEL, ask
from speech_text import to_speech, without_name

DEMO = st.session_state.get("public_demo", False)
CLOUD = cloud_model.service()
twin_tools.nothing_changes = DEMO
SAVED = Path(__file__).resolve().parents[1] / "saved_answers.json"

EXAMPLES = [
    "Which assets need attention?",
    "When was AHU-02 last serviced?",
    "Why is the Library too hot?",
    "Show all sensor readings",
]
DOING = {
    "what_needs_attention": "Checking alerts, certificates and urgent jobs",
    "list_equipment": "Looking in the equipment register",
    "repair_history": "Reading the repair jobs",
    "room_conditions": "Reading the room sensors",
    "explain_alert": "Finding the cause of the alert",
    "safety_certificates": "Checking the safety certificates",
    "data_quality": "Checking the data quality score",
    "search_documents": "Searching the PDF documents",
}


@st.cache_data(ttl=20, show_spinner=False)
def ollama_is_here():
    """On my laptop the model runs next to the dashboard, without the door."""
    try:
        return any(m.model == MODEL for m in ollama.Client(timeout=2).list().models)
    except (ConnectionError, httpx.HTTPError, ollama.ResponseError):
        return False


def show_sources(message):
    if message.get("unproven"):
        st.warning(f"Check this answer. These are not in our data: {', '.join(message['unproven'])}")
    if message.get("mixed"):
        st.warning(f"Check this answer. These do not belong together in our data: {', '.join(message['mixed'])}")
    if not message["steps"] and message.get("quick"):
        return
    if not message["steps"]:
        st.caption("⚪ From the AI's own knowledge, not from our building data. It can be wrong.")
        return
    if not message["sources"]:
        st.caption("⚪ We have no data about this, so there is no source to show.")
        return
    with st.expander(f"📎 Where this comes from ({len(message['sources'])})", expanded=len(message["sources"]) <= 4):
        for s in message["sources"]:
            page = ui.source_page(s["path"])
            if page:
                st.page_link(page[0], label=s["label"], icon="📊", query_params=page[1])
            elif (s["path"] or "").startswith("/documents/"):
                st.markdown(f"📄 [{s['label']}]({document_url(s['path']).replace(' ', '%20')})")
            else:
                st.markdown(s["label"])


@st.cache_resource
def fair_use():
    return FairUse(CLOUD["answers_a_day"])  # one for the whole website, not one for each visitor


def quick_answer(question):
    """Answer with normal code, without AI. Returns the same as ai_answer()."""
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state["chat"][:-1]]
    started = time.monotonic()
    try:
        with st.spinner("Looking in our data..."):
            result = quick_answers.answer(question, history, at=ui.moment())
    except httpx.HTTPError:
        if DEMO:
            return "**The free server is not answering.** Wait a minute, then ask again.", None
        problem = "**The API is not answering.** Start it in another Ubuntu window, then ask again:"
        return problem, "uv run python -m uvicorn api:app --app-dir src"
    except RuntimeError as error:  # the API is an old version
        return f"**{error}**", None
    result |= {"quick": True, "question": question, "seconds": time.monotonic() - started}
    st.session_state["chat"].append({"role": "assistant", "content": result["answer"], **result})
    return None, None


def ai_answer(question):
    """Returns (problem, command to fix it), or (None, None) when the answer is in the chat."""
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state["chat"][-9:-1]]
    if OWN_AI or not (DEMO and CLOUD):  # my own model has no daily limit
        return ask_the_model(question, history)
    # "And AHU-03?" depends on what was said before, and live readings change, so those are never remembered
    can_repeat = not history and ui.moment() is not None
    known = fair_use().remembered(question, ui.moment()) if can_repeat else None
    if known:
        st.session_state["chat"].append({"role": "assistant", "content": known["answer"], **known})
        return None, None
    if refused := fair_use().take(st.session_state.get("asked", 0)):
        return f"**{refused}** The saved answers below still work.", None
    problem, command = ask_the_model(question, history)
    if problem:
        fair_use().give_back()
        return problem, command
    st.session_state["asked"] = st.session_state.get("asked", 0) + 1
    if can_repeat:
        fair_use().remember(question, ui.moment(), st.session_state["chat"][-1])
    return None, None


def ask_the_model(question, history):
    status = st.status("Thinking...")
    words = st.empty()  # the answer appears here while it is being written
    shown = 0.0

    def show(text):
        """At most 12 times a second. Every new word would be too much work for the page, and it falls behind."""
        nonlocal shown
        if time.monotonic() - shown > 0.08:
            words.markdown(text)
            shown = time.monotonic()

    with status:
        try:
            result = ask(
                question,
                history,
                at=ui.moment(),
                on_step=lambda tool, _: status.update(label=DOING.get(tool, tool)),
                on_text=show,
            )
        except cloud_model.CloudBusy:
            status.update(label="The free AI service is busy", state="error")
            return "**The free AI models are overloaded just now.** Try again in a minute.", None
        except cloud_model.CloudRefused:
            status.update(label="The AI service refused the question", state="error")
            return "**The AI service could not answer this.** The owner can see the reason in the app's log.", None
        except cloud_model.CloudKeyProblem:
            status.update(label="The AI service refused the key", state="error")
            return "**Live answers are switched off just now.** The owner of this website must renew the AI key.", None
        except httpx.HTTPError:  # our own API, or my PC went away while it was writing. Must come before ConnectionError
            status.update(label="The API is not answering", state="error")
            if DEMO:
                return "**The free server is not answering.** Wait a minute, then ask again.", None
            problem = "**The API is not answering.** Start it in another Ubuntu window, then ask again:"
            return problem, "uv run python -m uvicorn api:app --app-dir src"
        except ConnectionError:
            status.update(label="The AI model is not running", state="error")
            return "**Ollama is not running.** Start it in another Ubuntu window, then ask again:", "ollama serve"
        except ollama.ResponseError as error:
            status.update(label="The AI model has a problem", state="error")
            if error.status_code == 404:
                return "**An AI model is missing.** Download both, then ask again:", (
                    f"ollama pull {MODEL}\nollama pull nomic-embed-text"
                )
            return f"**Ollama reported a problem:** {error.error}", None
        except RuntimeError as error:
            status.update(label="The API needs a restart", state="error")
            return f"**{error}**", None
        status.update(label="Done", state="complete")
    st.session_state["chat"].append({"role": "assistant", "content": result["answer"], **result})
    return None, None


def saved_chat():
    """Real answers from the AI model on the laptop, saved in a file earlier."""
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    st.info(
        f"These are real answers, saved on {ui.when(saved['saved_on'], clock=False)} from the free model "
        f"{saved['model']}, so dates and counts are as of that day."
    )
    st.write("Choose a question:")
    for number, (column, item) in enumerate(zip(st.columns(2) * 3, saved["answers"], strict=True)):
        if column.button(item["question"], width="stretch", key=f"saved_{number}"):
            st.session_state["saved_choice"] = number
    if "saved_choice" in st.session_state:
        item = saved["answers"][st.session_state["saved_choice"]]
        with st.chat_message("user"):
            st.markdown(item["question"])
        with st.chat_message("assistant"):
            st.markdown(item["content"])
            show_sources(item)


# ---------------------------------------------------------------
# THE PAGE
# ---------------------------------------------------------------
OWN_AI = home_model.is_awake() if home_model.is_set() else (not DEMO and ollama_is_here())
HAS_AI = bool(CLOUD) or not DEMO

st.title("Ask the building")
if OWN_AI:
    st.caption(
        "🟢 **The AI is online.** Talk about anything you like. For questions about this campus it looks in our own "
        "data and shows where the answer comes from. It can only read, never change anything."
    )
else:
    st.caption(
        "⚡ **Fast answers from our own data**, without an AI model. Ask about rooms, equipment, repairs, alerts, "
        "certificates and data quality. It can only read, never change anything."
        + (" The AI for free conversation is offline just now: its computer is switched off." if home_model.is_set() else "")
        + ("" if DEMO else " Your own AI is not running: start `home_ai.py` (window 1), wait for *The door is open*, and reload.")
        + ' Free conversation and "Hey Nova" work only while the AI is online.'
    )
    if CLOUD:
        st.caption(
            f"🤖 The button **Ask the AI** under an answer is optional and slower. It sends your question to "
            f"{CLOUD['name']}, an outside AI service, which may use it to improve AI models."
            + (f" Each visitor gets {VISITOR_LIMIT} AI answers." if DEMO else "")
        )
with st.expander("🔒 Privacy, and how to use the microphone"):
    st.markdown(
        "- **🎤 Dictate:** speak, and your words appear in the box. Check them, then press send.\n"
        "- **🗣️ Talk:** speak, and hear the answer. Then it listens again. Press Stop to end."
        + (' If it says so, wake it up with its name first, for example "Hey Nova". ' if OWN_AI else "")
        + (" You can interrupt it: just start talking.\n" if OWN_AI else "\n")
        + (
            "- The project owner's PC turns your voice into text, and does not save the sound. If it cannot, your browser "
            "does it. Chrome, for example, uses Google's servers for that.\n"
            if OWN_AI
            else "- Your browser turns your voice into text. Chrome, for example, uses Google's servers for that. This "
            "website gets only the text.\n"
        )
        + ("- Your questions are answered on the project owner's own PC, not by an AI company.\n" if OWN_AI else "")
        + "- **Voice:** choose one under the box, and press ▶ to hear it. Voices marked *online* belong to your browser, "
        "and its maker (for example Microsoft) gets the text of the answer to read it aloud.\n"
        "- Do not share personal information. AI can make mistakes."
    )
st.session_state.setdefault("chat", [])

clicked = None
if not st.session_state["chat"]:
    st.write("Try one of these, or ask your own question below:")
    examples = [*EXAMPLES[:3], "Explain a digital twin to a 10-year-old"] if OWN_AI else EXAMPLES
    for column, example in zip(st.columns(2) * 2, examples, strict=True):
        if column.button(example, width="stretch"):
            clicked = example
elif st.button("Start a new chat"):
    st.session_state["chat"] = []
    st.session_state.pop("speak", None)
    st.rerun()

for message in st.session_state["chat"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            show_sources(message)
            if message.get("quick"):
                st.caption(f"⚡ Answered in {max(message['seconds'], 0.1):.1f} seconds, without AI.")

ask_ai = None  # the question that the visitor wants to give to the borrowed AI
last = st.session_state["chat"][-1] if st.session_state["chat"] else {}
if HAS_AI and not OWN_AI and last.get("quick"):
    label = "🤖 Not what you meant? Ask the AI (slower)" if last["understood"] else "🤖 Ask the AI (slower)"
    if st.button(label):
        ask_ai = last["question"]

moment = ui.moment()
line = home_model.voice_line(api=PUBLIC_API_URL, demo=DEMO, at=moment and moment.isoformat()) if OWN_AI else None
with st.bottom:
    sent = chat_bar(
        speak=st.session_state.get("speak"),
        max_chars=2000 if OWN_AI or not DEMO else LONGEST_QUESTION,
        messages=len(st.session_state["chat"]),
        line=line,
        history=[{"role": m["role"], "content": m["content"][:2000]} for m in st.session_state["chat"][-8:]],
    )
typed = None
# The bar keeps its last message on every rerun, so we look at the number to see if it is a new one
if sent and sent["n"] != st.session_state.get("last_sent"):
    st.session_state["last_sent"] = sent["n"]
    if turn := sent.get("turn"):  # a finished turn from the voice line: only show it
        st.session_state["chat"] += [
            {"role": "user", "content": turn["question"]},
            {"role": "assistant", "content": turn["answer"], "steps": [], "sources": [], **turn["result"]},
        ]
        st.rerun()
    typed = without_name(sent["text"][:2000])
question = typed or clicked or ask_ai
if question:
    if ask_ai:
        quick = st.session_state["chat"].pop()  # the AI's answer takes the place of the quick one
    else:
        st.session_state["chat"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
    with st.chat_message("assistant"):
        problem, command = ai_answer(question) if ask_ai or OWN_AI else quick_answer(question)
        if problem and OWN_AI and not ask_ai:  # the PC was switched off in the middle, or too many people ask
            home_model.look_again()
            ollama_is_here.clear()
            problem, command = quick_answer(question)
        if problem:
            if ask_ai:
                st.session_state["chat"].append(quick)
            else:
                st.session_state["chat"].pop()  # an unanswered question should not confuse the next one
            st.error(problem)
            if command:
                st.code(command, language="bash")
            st.session_state["show_saved"] = DEMO  # the backup: visitors always get something
        else:
            st.session_state["show_saved"] = False
        if typed and sent["spoken"]:  # in talk mode the browser waits for something to say
            words = to_speech(st.session_state["chat"][-1]["content"]) if not problem else "Sorry, that did not work."
            st.session_state["speak"] = {"text": words, "n": sent["n"]}
        if not problem or (typed and sent["spoken"]):
            st.session_state["problem"] = problem
            st.rerun()

if problem := st.session_state.pop("problem", None):
    st.error(problem)
if st.session_state.get("show_saved"):
    st.subheader("Saved answers")
    saved_chat()
