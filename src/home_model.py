"""MY OWN AI MODEL, SEEN FROM THE WEBSITE: is my PC on, and how do I talk to it? (Module 11)

The other end is src/home_ai.py, on the PC with the graphics card. Two secrets switch it on:
    HOME_AI_URL   the address that Tailscale Funnel gave to the PC, https://....ts.net
    HOME_AI_KEY   the key that  uv run python src/home_ai.py key  shows
"""

import os
import time
from threading import Lock

import httpx
import ollama

REMEMBER = 30  # seconds before we ask the PC again if it is awake
_known = {"until": 0.0, "awake": False}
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
            except httpx.HTTPError as error:
                print(f"My own AI is not reachable: {error!r}")
                awake = False
            _known.update(until=time.monotonic() + REMEMBER, awake=awake)
        return _known["awake"]


def look_again():
    """A chat failed. Do not trust what we remember: ask the PC again next time."""
    _known["until"] = 0.0


def client():
    return ollama.Client(host=_url(), **_door())
