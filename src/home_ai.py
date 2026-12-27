"""THE DOOR TO MY OWN AI: lets the public website use the AI model on this PC, and nothing else (Module 11).

    visitor -> website -> Tailscale Funnel (https) -> THIS PROGRAM -> Ollama -> graphics card

Why not open Ollama itself to the internet? Ollama has no password. Anybody could use our graphics card, delete
our models or download new ones. So Ollama stays private, and this small door stands in front of it:
  1. Without the secret key nobody gets in.
  2. It can do ONE thing: chat or talk, with ONE model. All other Ollama commands do not exist here.
  3. A conversation has a maximum size, and the queue has a maximum length.
  4. Visitors cannot open files or start programs. They only send words, and only get words and sound back.

It starts Ollama too, if that is not running yet. Start (and leave the window open):
    uv run --group voice python src/home_ai.py
Show the key again:
    uv run python src/home_ai.py key
"""

import asyncio
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.responses import StreamingResponse

import ask
import ears
import voice_line
import voices

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / ".home_ai_key"  # in .gitignore, so it never goes to GitHub
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("TWIN_MODEL", "qwen3.5:9b")
PORT = 8100
LONGEST_TALK = 200_000  # letters in one request, tool results included
LONGEST_ANSWER = 1500  # tokens (a token is about 3/4 of a word)
MEMORY = 16384  # tokens the model can keep in mind at once
QUEUE = 8  # people who may wait. The next one hears "busy", and the website gives its fast answer instead
SETTINGS = {"num_ctx": MEMORY, "num_predict": LONGEST_ANSWER}
_card = asyncio.Semaphore(1)  # one graphics card, so one answer at a time
_inside = 0  # people being answered or waiting


def my_key():
    """The secret key. Made once, by the computer, so it is long and impossible to guess."""
    if not KEY_FILE.exists():
        KEY_FILE.touch(mode=0o600)  # only my own user can read it
        KEY_FILE.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return KEY_FILE.read_text(encoding="utf-8").strip()


def check_key(authorization: str = Header(default="")):
    # compare_digest takes equally long for every wrong key, so the time gives no hint
    if not hmac.compare_digest(authorization.encode(), f"Bearer {my_key()}".encode()):
        raise HTTPException(401, "Wrong key")


def clean(body):
    """Keep only what a chat needs. The visitor's side can't choose the model or its settings."""
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list) or not messages:
        raise HTTPException(422, "messages is missing")
    allowed = ("role", "content", "tool_calls", "tool_name")
    if not all(isinstance(m, dict) and m.get("role") in ("system", "user", "assistant", "tool") for m in messages):
        raise HTTPException(422, "a message is not right")
    return {
        "model": MODEL,
        "messages": [{k: m[k] for k in allowed if m.get(k) is not None} for m in messages],
        "tools": body.get("tools") or [],
        "stream": True,
        "think": False,  # thinking first makes the model a bit smarter, but the visitor waits much longer
        "keep_alive": "60m",
        "options": SETTINGS | {"temperature": 0.3},
    }


@asynccontextmanager
async def lifespan(app):
    # No limit on the time between two words: loading the model can take a minute
    app.state.ollama = httpx.AsyncClient(base_url=OLLAMA, timeout=httpx.Timeout(300, connect=5))
    yield
    await app.state.ollama.aclose()


# No /docs page here: a door does not need to show strangers what is behind it
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health", dependencies=[Depends(check_key)])
async def health():
    """The website asks this before each chat: are you awake?"""
    try:
        tags = (await app.state.ollama.get("/api/tags", timeout=3)).json()
    except httpx.HTTPError as error:
        raise HTTPException(503, "Ollama is not running") from error
    if MODEL not in [m["name"] for m in tags.get("models", [])]:
        raise HTTPException(503, f"The model {MODEL} is not downloaded")
    return {"status": "ok", "model": MODEL, "waiting": _inside, "voices": voices.menu()}


@app.post("/api/chat", dependencies=[Depends(check_key)])
async def chat(request: Request):
    """The same address and form as Ollama's own chat, so the website can use the normal ollama library."""
    global _inside
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > LONGEST_TALK:
            raise HTTPException(413, "This conversation is too long")
    try:
        question = clean(json.loads(raw))
    except ValueError as error:
        raise HTTPException(422, "This is not JSON") from error
    if _inside >= QUEUE:
        raise HTTPException(503, "Too many people are waiting")

    _inside += 1
    await_turn = True
    try:
        await _card.acquire()
        await_turn = False
        sent = app.state.ollama.build_request("POST", "/api/chat", json=question)
        answer = await app.state.ollama.send(sent, stream=True)
    except BaseException as error:
        _inside -= 1
        if not await_turn:
            _card.release()
        if isinstance(error, httpx.HTTPError):
            raise HTTPException(503, "Ollama is not answering") from error
        raise

    async def words():
        """Pass every word on at once. If the visitor leaves, stop, so the next one gets the card."""
        global _inside
        try:
            async for piece in answer.aiter_bytes():
                yield piece
        finally:
            _inside -= 1
            _card.release()
            await answer.aclose()

    return StreamingResponse(words(), status_code=answer.status_code, media_type="application/x-ndjson")


@app.websocket("/voice")
async def voice(browser: WebSocket):
    """The voice line. A browser can't keep a secret key, so here a signed ticket opens the door."""
    await voice_line.call(browser, my_key(), _card)


# ---------------------------------------------------------------
# STARTING UP
# ---------------------------------------------------------------
def ollama_is_up():
    try:
        return httpx.get(f"{OLLAMA}/api/version", timeout=2).is_success
    except httpx.HTTPError:
        return False


def start_ollama():
    """Returns the program if we started it, or None if it was running already."""
    if ollama_is_up():
        print("Ollama is already running.")
        return None
    if not shutil.which("ollama"):
        sys.exit("Ollama is not installed. See Module 9 in docs/journal-module-9.md")
    print("Starting Ollama...")
    # These two make the conversation take about half the space on the graphics card
    save_memory = {"OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0"}
    program = subprocess.Popen(
        ["ollama", "serve"], env=save_memory | os.environ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    for _ in range(60):
        if ollama_is_up():
            return program
        time.sleep(0.5)
    program.terminate()
    sys.exit("Ollama did not start. Run  ollama serve  in another window to see why.")


def load_model():
    """Put the model on the graphics card now, so the first visitor does not wait for it."""
    print(f"Loading {MODEL}. This can take a minute...")
    # The same settings as in a chat: with other settings Ollama would load the model again
    ready = httpx.post(
        f"{OLLAMA}/api/generate", json={"model": MODEL, "keep_alive": "60m", "options": SETTINGS}, timeout=600
    )
    if ready.status_code == 404:
        sys.exit(f"The model is not downloaded yet. Run:  ollama pull {MODEL}")
    ready.raise_for_status()
    for model in httpx.get(f"{OLLAMA}/api/ps", timeout=10).json()["models"]:
        if model["name"] == MODEL:
            print(f"{100 * model['size_vram'] / model['size']:.0f}% of the model is on the graphics card.")


def read_rules():
    """Let the model read our rules and the list of tools once. Ollama remembers the beginning of a conversation,
    so the first visitor does not wait for that."""
    started = time.monotonic()
    talk = [{"role": "system", "content": ask.system_prompt(None, "home")}, {"role": "user", "content": "Hello"}]
    question = {"model": MODEL, "messages": talk, "tools": [t.model_dump(exclude_none=True) for t in ask.MENU]}
    settings = {"stream": False, "think": False, "keep_alive": "60m", "options": SETTINGS | {"num_predict": 40}}
    answer = httpx.post(f"{OLLAMA}/api/chat", json=question | settings, timeout=600).json()
    speed = answer.get("eval_count", 0) / max(answer.get("eval_duration", 0) / 1e9, 0.001)
    print(f"The model read its rules in {time.monotonic() - started:.1f} s, and writes {speed:.0f} tokens a second.")


if __name__ == "__main__":
    if sys.argv[1:] == ["key"]:
        sys.exit(print(my_key()))
    ours = start_ollama()
    try:
        load_model()
        voices.load_voices()
        ears.load_ears()
        read_rules()
        my_key()
        print(f"\nThe door is open on port {PORT}. Leave this window open. Ctrl+C closes it.")
        # 127.0.0.1 = only this PC can reach the door. Tailscale Funnel runs on this PC and brings the visitors
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    finally:
        if ours:
            ours.terminate()
