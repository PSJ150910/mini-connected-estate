"""The chat bar with a microphone, as one Python function: chat_bar(...) (Module 11).

Three ways to ask: type, dictate (your words appear in the box, you check and send them), or talk (you speak, it
answers aloud, then listens again). Listening and speaking are done by the visitor's own browser
(frontend/index.html). So they are free, they also work when my PC is off, and they need no graphics card.
"""

import re
from pathlib import Path

import streamlit.components.v1 as components

_bar = components.declare_component("chat_bar", path=str(Path(__file__).parent / "frontend"))
LONGEST_SPEECH = 600  # letters, about 40 seconds. Nobody wants to listen to a whole page


def chat_bar(speak=None, max_chars=2000, messages=0, key="chat_bar"):
    """Returns {"text": "...", "n": number of this message, "spoken": True when it came from talk mode}, or None.

    speak: {"text": "...", "n": ...} is read aloud once, but only while the visitor is in talk mode.
    messages: how many messages the chat has, so the page scrolls down when a new one arrives.
    """
    return _bar(speak=speak, max_chars=max_chars, messages=messages, key=key, default=None)


def to_speech(markdown):
    """Make an answer pleasant to hear: no stars, links or tables, and not too long."""
    lines = markdown.replace("```", "\n").splitlines()
    table = any(line.lstrip().startswith("|") for line in lines)
    text = "\n".join(line for line in lines if not line.lstrip().startswith("|"))
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [words](address) -> words
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(?:[-*+]|#+|>)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`#]|(?<!\w)_|_(?!\w)", "", text)
    text = text.replace("°C", " degrees").replace("CO₂", "C O 2").replace("CO2", "C O 2")
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)  # no emojis
    parts = [line.strip() for line in text.splitlines() if line.strip()]
    text = " ".join(p if p[-1] in ".!?:;," else f"{p}." for p in parts)
    text = re.sub(r"\s+", " ", text)
    if len(text) > LONGEST_SPEECH:
        cut = text[:LONGEST_SPEECH]
        end = max(cut.rfind(mark) for mark in (". ", "! ", "? "))
        text = (cut[: end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + ".") + " The rest is on the screen."
    elif table:
        text = f"{text} The table is on the screen.".strip()
    return text
