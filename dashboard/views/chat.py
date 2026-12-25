"""Ask the building: questions in plain English, answered from our own data, with sources (Module 9).

Every question is first answered WITHOUT AI, by normal code (src/quick_answers.py). That takes about a second, is free
and has no limit. Under the answer is a button to ask an AI model instead (Module 10):
  - On your laptop: a local model.
  - On the public website with an AI key in its secrets: a borrowed model, with fair-use limits for visitors.
  - On the public website without the key: no button. If the AI fails, answers that were saved earlier are shown.
"""

import json
import sys
import time
from pathlib import Path

import httpx
import ollama
import streamlit as st
import ui
from api_client import document_url
from fair_use import LONGEST_QUESTION, VISITOR_LIMIT, FairUse

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import cloud_model
import quick_answers
import twin_tools
from ask import MODEL, ask

DEMO = st.session_state.get("public_demo", False)
CLOUD = cloud_model.service()
twin_tools.nothing_changes = DEMO
HAS_AI = bool(CLOUD) or not DEMO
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


def show_sources(message):
    if message.get("unproven"):
        st.warning(f"Check this answer. These are not in our data: {', '.join(message['unproven'])}")
    if message.get("mixed"):
        st.warning(f"Check this answer. These do not belong together in our data: {', '.join(message['mixed'])}")
    if not message["steps"] and message.get("quick"):
        return
    if not message["steps"]:
        st.caption("⚪ No building data was used for this answer.")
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
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state["chat"][-7:-1]]
    if not (DEMO and CLOUD):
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
    with st.status("Thinking...") as status:
        try:
            result = ask(
                question, history, at=ui.moment(), on_step=lambda tool, _: status.update(label=DOING.get(tool, tool))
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
        except httpx.HTTPError:  # must come before ConnectionError: it means our own API, not Ollama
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


st.title("Ask the building")
st.caption(
    "⚡ Fast answers from our own data, without an AI model. Ask about rooms, equipment, repairs, alerts, "
    "certificates and data quality. It can only read, never change anything."
)
if CLOUD:
    st.caption(
        f"🤖 The button **Ask the AI** under an answer is optional and slower. 🔒 It sends your question to "
        f"{CLOUD['name']}, an outside AI service, which may use it to improve AI models. Do not type personal "
        "information. AI can make mistakes." + (f" Each visitor gets {VISITOR_LIMIT} AI answers." if DEMO else "")
    )
elif HAS_AI:
    st.caption(f"🤖 The button **Ask the AI** under an answer is optional. It uses {MODEL} on this computer.")
st.session_state.setdefault("chat", [])

clicked = None
if not st.session_state["chat"]:
    st.write("Try one of these, or type your own question below:")
    for column, example in zip(st.columns(2) * 2, EXAMPLES, strict=True):
        if column.button(example, width="stretch"):
            clicked = example
elif st.button("Start a new chat"):
    st.session_state["chat"] = []
    st.rerun()

for message in st.session_state["chat"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            show_sources(message)
            if message.get("quick"):
                st.caption(f"⚡ Answered in {max(message['seconds'], 0.1):.1f} seconds, without AI.")

ask_ai = None  # the question that the visitor wants to give to the AI
last = st.session_state["chat"][-1] if st.session_state["chat"] else {}
if HAS_AI and last.get("quick"):
    label = "🤖 Not what you meant? Ask the AI (slower)" if last["understood"] else "🤖 Ask the AI (slower)"
    if st.button(label):
        ask_ai = last["question"]

typed = st.chat_input(
    "Ask about rooms, equipment, repairs, certificates...", max_chars=LONGEST_QUESTION if DEMO else None
)
question = typed or clicked or ask_ai
if question:
    if ask_ai:
        quick = st.session_state["chat"].pop()  # the AI's answer takes the place of the quick one
    else:
        st.session_state["chat"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
    with st.chat_message("assistant"):
        problem, command = ai_answer(question) if ask_ai else quick_answer(question)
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
            st.rerun()

if st.session_state.get("show_saved"):
    st.subheader("Saved answers")
    saved_chat()
