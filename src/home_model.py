"""MY OWN AI MODEL, SEEN FROM THE WEBSITE: is my PC on, and how do I talk to it? (Module 11)

The other end is src/home_ai.py, on the PC with the graphics card. Two secrets switch it on:
    HOME_AI_URL   the address that Tailscale Funnel gave to the PC, https://....ts.net
    HOME_AI_KEY   the key that  uv run python src/home_ai.py key  shows
"""

import os
import time
from pathlib import Path
from threading import Lock

import httpx
import ollama

import voice_ticket

KEY_FILE = Path(__file__).resolve().parent.parent / ".home_ai_key"
HERE = "http://localhost:8100"
REMEMBER = 30  # seconds before we ask the PC again if it is awake
_known = {"until": 0.0, "awake": False, "voices": []}
_lock = Lock()


def is_set():
    return bool(os.environ.get("HOME_AI_URL", "").strip() and os.environ.get("HOME_AI_KEY", "").strip())


def _door():
    return {
        "headers": {"Authorization": f"Bearer {os.environ['HOME_AI_KEY'].strip()}"},
        "timeout": httpx.Timeout(300, connect=5),
    }


def _url():
    return os.environ["HOME_AI_URL"].strip().rstrip("/")


def _voices(answer):
    """The voices of the PC. An older program on the PC does not send them."""
    try:
        return answer.json().get("voices", [])
    except ValueError:
        return []


def is_awake():
    """Is the PC on, with the door open? Shared by all visitors, so a PC that is off is not asked all the time."""
    if not is_set():
        return False
    with _lock:
        if time.monotonic() >= _known["until"]:
            try:
                answer = httpx.get(f"{_url()}/health", **(_door() | {"timeout": 4}))
                if not answer.is_success:  # the owner sees the reason in the app's log
                    print(f"My own AI said: {answer.status_code} {answer.text[:200]}")
                awake = answer.is_success
                if awake:
                    _known["voices"] = _voices(answer)
            except httpx.HTTPError as error:
                print(f"My own AI is not reachable: {error!r}")
                awake = False
            _known.update(until=time.monotonic() + REMEMBER, awake=awake)
        return _known["awake"]


def look_again():
    """A chat failed. Do not trust what we remember: ask the PC again next time."""
    _known["until"] = 0.0


def voice_line(**facts):
    """The address of the direct voice line and a signed ticket for it, or None (src/voice_line.py).
    With "voices", the voices that the PC can speak with."""
    if is_set():
        return {
            "url": _url().replace("http", "ws", 1) + "/voice",
            "ticket": voice_ticket.make(os.environ["HOME_AI_KEY"].strip(), **facts),
            "voices": _known["voices"],
        }
    # On the PC itself, the key is in a file and the door is next to us
    if not KEY_FILE.exists():
        return None
    try:
        key = KEY_FILE.read_text(encoding="utf-8").strip()
        answer = httpx.get(f"{HERE}/health", headers={"Authorization": f"Bearer {key}"}, timeout=2)
        if not answer.is_success:
            return None
    except httpx.HTTPError:
        return None
    return {
        "url": HERE.replace("http", "ws", 1) + "/voice",
        "ticket": voice_ticket.make(key, **facts),
        "voices": _voices(answer),
    }


def client():
    return ollama.Client(host=_url(), **_door())
