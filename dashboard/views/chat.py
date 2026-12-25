"""Ask the building: questions in plain English, answered from our own data, with sources (Module 9).

On your laptop a local AI model answers. The free website has no graphics card for one, so there
visitors choose from questions whose answers were saved earlier (src/save_answers.py, Module 10).
"""

import json
import sys
from pathlib import Path

import httpx
import ollama
import streamlit as st
import ui
from api_client import document_url

DEMO = st.session_state.get("public_demo", False)
SAVED = Path(__file__).resolve().parents[1] / "saved_answers.json"
if not DEMO:  # these need a lot of memory, which free hosting does not have
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    from ask import MODEL, ask

EXAMPLES = [
    "Which assets need attention?",
    "When was AHU-02 last serviced?",
    "Why is the Library too hot?",
    "Which safety certificates are overdue?",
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


def answer(question):
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state["chat"][-7:-1]]
    with st.status("Thinking...") as status:
        try:
            result = ask(
                question, history, at=ui.moment(), on_step=lambda tool, _: status.update(label=DOING.get(tool, tool))
            )
        except httpx.HTTPError:  # must come first: it means our own API, not Ollama
            status.update(label="The API is not answering", state="error")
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
    """The public website: real answers from the AI model, saved in a file earlier."""
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    st.info(
        f"This free website has no graphics card for an AI model. These are real answers, saved on "
        f"{ui.when(saved['saved_on'], clock=False)} from the free model {saved['model']}, so dates and "
        "counts are as of that day. To ask your own questions, run the project on your computer."
    )
    st.write("Choose a question:")
    for number, (column, item) in enumerate(zip(st.columns(2) * 3, saved["answers"], strict=True)):
        if column.button(item["question"], width="stretch"):
            st.session_state["saved_choice"] = number
    if "saved_choice" in st.session_state:
        item = saved["answers"][st.session_state["saved_choice"]]
        with st.chat_message("user"):
            st.markdown(item["question"])
        with st.chat_message("assistant"):
            st.markdown(item["content"])
            show_sources(item)


st.title("Ask the building")
if DEMO:
    saved_chat()
    st.stop()
st.caption(
    f"A free AI model ({MODEL}) that runs on this computer. It looks up every fact in our own data. "
    "It can only read, never change anything."
)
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

question = st.chat_input("Ask about rooms, equipment, repairs, certificates...") or clicked
if question:
    st.session_state["chat"].append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        problem, command = answer(question)
        if problem:
            st.session_state["chat"].pop()  # an unanswered question should not confuse the next one
            st.error(problem)
            if command:
                st.code(command, language="bash")
        else:
            st.rerun()
