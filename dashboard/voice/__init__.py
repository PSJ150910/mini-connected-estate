"""The chat bar with a microphone, as one Python function: chat_bar(...) (Module 11).

Three ways to ask: type, dictate (your words appear in the box, you check and send them), or talk (you speak, it
answers aloud).

Talking works in two ways:
  - PC on: a direct line to src/voice_line.py. It speaks while it still writes, and you can interrupt it.
  - PC off: the browser reads the finished answer aloud, then listens again.
In both, the visitor's own browser turns speech into text. That is free and needs no graphics card.
"""

from pathlib import Path

import streamlit.components.v1 as components

_bar = components.declare_component("chat_bar", path=str(Path(__file__).parent / "frontend"))


def chat_bar(speak=None, max_chars=2000, messages=0, line=None, history=(), key="chat_bar"):
    """What the visitor sent: {"text": "...", "n": number of this message, "spoken": True when it came from talk mode}.
    Or, with a direct voice line, a finished turn: {"turn": {"question": ..., "answer": ..., ...}, "n": ...}. Or None.

    speak: {"text": "...", "n": ...} is read aloud once, but only while the visitor is in talk mode.
    messages: how many messages the chat has, so the page scrolls down when a new one arrives.
    line: {"url": "wss://...", "ticket": "..."} is the direct voice line to my PC (src/voice_line.py), or None.
    history: the last messages, so that "and AHU-03?" also works on the voice line.
    """
    return _bar(
        speak=speak, max_chars=max_chars, messages=messages, line=line, history=list(history), key=key, default=None
    )
