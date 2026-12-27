"""THE VOICE LINE: a phone call between the visitor's browser and the AI on this PC (Module 11).

It is "full duplex", like a real phone: both sides can send at the same time. So the visitor can interrupt.

    browser: your sound --> ears.py --> your words --> the AI writes --> sentence 1 --> voice --+
    browser: plays sentence 1  <-------------------------------------------------------------------------+
             (sentence 2 is being written and spoken in the meantime)

The ears are in ears.py. Without them the browser listens itself, and sends words.
The voice is Kokoro, a small open model (92 MB). It runs on the processor, because the graphics card is full with
the big model. home_ai.py downloads it once.
"""

import asyncio
import base64
import json
import os
import threading
import time
from datetime import datetime

import httpx
import numpy as np
import ollama
from fastapi import WebSocket, WebSocketDisconnect

import ask
import ears
import twin_tools
import voice_ticket
from ears import FOLDER, Listener, download
from speech_text import Sentences

FILES = {
    "kokoro-v1.0.int8.onnx": 92361271,  # name: size in bytes, to notice a broken download
    "voices-v1.0.bin": 28214398,
}
FROM = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
VOICE = os.environ.get("TWIN_VOICE", "bm_george")  # a calm British man. Others: af_heart, bf_emma, am_michael
LONGEST_QUESTION = 1000  # letters
MOST_CALLS = 5  # browsers connected at the same time
SILENT_FOR = 300  # seconds in which nobody talks, then we hang up
BIGGEST_PIECE = 64_000  # bytes of sound in one message, 2 seconds
SHORT = (
    "\n\nThis is a spoken conversation. Your answer is read aloud. Talk like a person on the phone: one to three short "
    "sentences, the answer first. Only when they ask for a story or for details, say up to ten sentences. "
    "No lists, tables, headings, symbols or emojis. The question comes from speech "
    "recognition, so a word can be wrong: use the most likely meaning."
)
_voice = None
_calls = 0


class Interrupted(Exception):
    """The visitor started to speak, or hung up."""


def load_voice():
    """Download the voice if needed (once), and warm it up. Without it the browser's own voice is used."""
    global _voice
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        print("The natural voice is not installed. Start me with:  uv run --group voice python src/home_ai.py")
        return False
    try:
        for name, size in FILES.items():
            download(FROM + name, FOLDER / name, size)
    except (httpx.HTTPError, OSError) as error:
        print(f"Could not download the voice ({error!r}). Start me again to try again.")
        return False
    _voice = Kokoro(str(FOLDER / "kokoro-v1.0.int8.onnx"), str(FOLDER / "voices-v1.0.bin"))
    started = time.monotonic()
    seconds = len(sound("Hello, I am ready to talk with you.")) / 2 / 24000
    print(f"The voice is ready. It speaks {seconds / (time.monotonic() - started):.1f} times faster than real time.")
    return True


def sound(text):
    """Text -> sound, as 16-bit numbers, 24,000 of them for each second."""
    samples, _ = _voice.create(text, voice=VOICE, lang="en-gb" if VOICE.startswith("b") else "en-us")
    return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


def answer_aloud(question, history, facts, send, stop):
    """One turn. Runs in its own thread. The AI writes, and a second thread speaks each sentence that is complete."""
    started = time.monotonic()
    timing = {}
    sentences = Sentences()
    waiting = []  # sentences to speak
    news = threading.Condition()
    finished = False

    def speaker():
        while True:
            with news:
                news.wait_for(lambda: waiting or finished or stop.is_set())
                if stop.is_set() or not waiting:
                    return
                text = waiting.pop(0)
            pcm = base64.b64encode(sound(text)).decode() if _voice else None  # None: the browser's own voice speaks
            if stop.is_set():
                return
            timing.setdefault("voice", time.monotonic() - started)
            send({"type": "say", "text": text, "sound": pcm})

    def speak(texts):
        with news:
            waiting.extend(texts)
            news.notify()

    def on_text(text):
        if stop.is_set():
            raise Interrupted
        timing.setdefault("text", time.monotonic() - started)
        if sentences.changed(text):  # it corrects itself, or it wrote something before it used a tool
            if sentences.spoken:
                speak(["Sorry, let me say that again."])
            sentences.start_again()
        send({"type": "text", "text": text})
        speak(sentences.new(text))

    def on_step(tool, arguments):
        if stop.is_set():
            raise Interrupted
        if not timing.get("step"):  # looking things up takes a moment. A person would say this too
            timing["step"] = time.monotonic() - started
            speak(["Let me check."])

    twin_tools.API_URL = facts["api"]
    twin_tools.nothing_changes = facts["demo"]
    at = datetime.fromisoformat(facts["at"]) if facts["at"] else None
    voice = threading.Thread(target=speaker, daemon=True)
    voice.start()
    try:
        result = ask.ask(question, history, at=at, on_step=on_step, on_text=on_text, extra_rules=SHORT)
        speak(sentences.new(result["answer"], finished=True))
    finally:
        with news:
            finished = True
            news.notify()
    voice.join()
    if stop.is_set():
        raise Interrupted
    print("Voice: " + ", ".join(f"first {k} after {v:.1f} s" for k, v in timing.items()))
    return result | {"first_sound": timing.get("voice")}


def tidy_history(history):
    """The browser sends the last messages. Trust nothing: only the two roles, only text, not too long."""
    good = [
        {"role": m["role"], "content": m["content"][:2000]}
        for m in (history if isinstance(history, list) else [])[-8:]
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
    ]
    return good


async def call(browser: WebSocket, key, card):
    """One phone call, from "hello" until somebody hangs up. card = the lock of the graphics card."""
    global _calls
    await browser.accept()
    if _calls >= MOST_CALLS:
        return await browser.close(1013, "Too many calls")
    _calls += 1
    loop = asyncio.get_running_loop()
    post = asyncio.Queue()  # everything for the browser goes through here, in the right order
    stop, turn = threading.Event(), None
    listener = None  # the ears, when the browser sends sound
    last = time.monotonic()

    async def postman():
        while True:
            message = await post.get()
            await browser.send_text(json.dumps(message))

    async def one_turn(number, question, history, facts, stop):
        def send(message):
            if not stop.is_set():
                loop.call_soon_threadsafe(post.put_nowait, message | {"n": number})

        try:
            async with card:
                if stop.is_set():
                    return
                # shield: when the visitor hangs up, the thread must have stopped before the next one gets the card
                work = asyncio.create_task(asyncio.to_thread(answer_aloud, question, history, facts, send, stop))
                try:
                    result = await asyncio.shield(work)
                except asyncio.CancelledError:
                    stop.set()
                    await asyncio.wait([work])
                    raise
            send({"type": "done", "result": result})
        except Interrupted:
            pass
        except (httpx.HTTPError, ollama.ResponseError, OSError, RuntimeError, ValueError, LookupError) as error:
            # The call goes on, also when one answer went wrong
            print(f"The voice line had a problem: {error!r}")
            send({"type": "problem"})

    delivery = asyncio.create_task(postman())
    try:
        while True:
            packet = await asyncio.wait_for(browser.receive(), SILENT_FOR)
            if packet["type"] == "websocket.disconnect":
                break
            if packet.get("bytes") is not None:  # sound from the microphone
                piece = packet["bytes"]
                if listener and len(piece) <= BIGGEST_PIECE and len(piece) % 2 == 0:
                    listener.hear(piece)
                    if turn and not turn.done():
                        last = time.monotonic()
                    if time.monotonic() - max(last, listener.last_heard) > SILENT_FOR:
                        await browser.close(4000, "Nobody is talking")
                        break
                continue
            raw = packet.get("text") or ""
            message = json.loads(raw) if len(raw) < 50_000 else {}
            if not isinstance(message, dict):
                break
            last = time.monotonic()
            if message.get("type") in ("stop", "ask"):
                stop.set()  # a new question also ends the old answer
            if message.get("type") == "finish" and listener:
                await listener.finish()
            if message.get("type") not in ("ask", "listen"):
                continue
            facts = voice_ticket.read(message.get("ticket"), key)
            if not facts:
                await browser.close(1008, "This ticket is not valid")
                break
            if message["type"] == "listen":  # the browser asks: can you listen for me?
                if ears.ready() and not listener:
                    listener = Listener(post.put_nowait)
                post.put_nowait({"type": "ears", "on": bool(listener)})
                continue
            question = str(message.get("text", "")).strip()[:LONGEST_QUESTION]
            if question:
                stop = threading.Event()
                turn = asyncio.create_task(
                    one_turn(message.get("n"), question, tidy_history(message.get("history")), facts, stop)
                )
    except (WebSocketDisconnect, TimeoutError, ValueError, RuntimeError):
        pass
    finally:
        stop.set()
        delivery.cancel()
        _calls -= 1
        if turn:
            await asyncio.wait([turn])
        if listener:
            await listener.close()
        try:
            await browser.close()
        except (RuntimeError, WebSocketDisconnect):  # it is closed already
            pass
