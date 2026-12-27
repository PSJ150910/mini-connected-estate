"""THE EARS: my PC listens by itself, instead of the browser (Module 11). Used by voice_line.py.

    microphone sound --> 1. is this a voice?  --> 2. is the sentence finished? --> 3. which words are this?
                         (Silero VAD, 2 MB)       (Smart Turn, 9 MB)               (Qwen3-ASR, 1 GB)

1. A fan, a keyboard or a door is not a voice, so it is thrown away here.
2. A short pause does not end your turn. Smart Turn listens to the MELODY of your voice: "Which room is..." sounds
   unfinished, so we wait longer. "Which room is the hottest?" sounds finished, so the answer can start.
3. Qwen3-ASR was trained on many accents. It also gets a list of our own words, such as "Block C" and "AHU-02".

All three are free, open models. They run on the processor, because the graphics card is full with the big model.
The sound stays in memory only. It is never saved.
"""

import asyncio
import os
import re
import tarfile
import threading
import time
from collections import deque
from pathlib import Path

import httpx
import numpy as np

FOLDER = Path(__file__).resolve().parent.parent / "data" / "processed" / "voice"
PIPECAT = "https://raw.githubusercontent.com/pipecat-ai/pipecat/v1.19.0/src/pipecat/audio/"
SMALL_FILES = {  # name: (address, size in bytes)
    "silero_vad.onnx": (PIPECAT + "vad/data/silero_vad.onnx", 2327524),
    "smart-turn-v3.2-cpu.onnx": (PIPECAT + "turn/smart_turn/data/smart-turn-v3.2-cpu.onnx", 8679182),
}
WRITER = "sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25"
WRITER_FROM = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{WRITER}.tar.bz2"
WRITER_SIZE = 878702423
OUR_WORDS = os.environ.get(  # words that it wrote wrongly in my tests, and words of our campus. No comma inside a word
    "TWIN_WORDS",
    "Greenfield Academy,Block A,Block B,Block C,AHU-01,AHU-02,AHU,FCU,CO2,work order,heating valve,stop,hottest",
)
NAME = os.environ.get("TWIN_NAME", "Nova")  # "Hey Nova" wakes it up. A new name: test it, not every name is heard well
CALL = re.compile(rf"(?:\b(?:hey|hay|hi|hello|ok|okay)\b[\s,.!]*|^\W*){re.escape(NAME)}\b[\s,.!?]*", re.IGNORECASE)

RATE = 16000  # numbers per second of sound
STEP = 512  # we look at the sound in steps of 32 ms
VOICE, STILL_VOICE = 0.5, 0.35  # how sure Silero must be to start, and to go on
START = 6  # steps (0.2 s) with a voice, then somebody really talks. A click or a cough is shorter
BEFORE = 20  # steps (0.6 s) that we keep from before the start, so the first word is complete
PAUSE = 8  # steps (0.25 s) of silence: time to ask "was this the end?"
END = 11  # steps (0.35 s) of silence, when the sentence sounds finished. Going on is still possible after that
PATIENCE = 78  # steps (2.5 s) of silence, when it does not. People stop to think
LOOK = 40  # steps (1.3 s) between two looks at the words while somebody talks
FIRST_LOOK = 16  # steps (0.5 s) until the first look, so an interruption is noticed soon
LONG = 125  # steps (4 s). A longer talk is written down in parts, in a pause
LONGEST = 625  # steps (20 s). Then we cut also without a pause
FINISHED = 0.5  # how sure Smart Turn must be
MOST_LETTERS = 1000  # then the turn ends, also when somebody (or a television) never stops
MORE_COMES = ("and", "or", "but", "because", "so", "the", "a", "an", "of", "to", "for", "with", "um", "uh", "hmm")

DIGITS = {"zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
MACHINE = re.compile(rf"\b(a ?h ?u|f ?c ?u)[ -]*(0|zero|oh)[ -]?([1-5]|{'|'.join(DIGITS)})\b", re.IGNORECASE)

_silero = _smart_turn = _writer = None
_one_at_a_time = threading.Lock()


def download(address, path, size):
    """Get a file once. A broken download is noticed by its size."""
    if path.exists() and path.stat().st_size == size:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {path.name} ({size / 1e6:.0f} MB, only once)...")
    part = path.with_name(path.name + ".part")
    with httpx.stream("GET", address, follow_redirects=True, timeout=60) as answer, part.open("wb") as file:
        answer.raise_for_status()
        for piece in answer.iter_bytes():
            file.write(piece)
    if part.stat().st_size != size:
        raise OSError(f"{path.name} is not complete")
    part.replace(path)


def download_box(address, name, size):
    """The same for a packed folder (.tar.bz2). The packed file is deleted afterwards. Gives back the folder."""
    home = FOLDER / name
    if not (home / "complete").exists():
        packed = FOLDER / f"{name}.tar.bz2"
        download(address, packed, size)
        print(f"Unpacking {name}. This can take a minute or two...")
        try:
            with tarfile.open(packed) as box:
                box.extractall(FOLDER, filter="data")
        except (tarfile.TarError, EOFError) as error:
            raise OSError(f"{packed.name} is broken") from error
        (home / "complete").touch()
        packed.unlink()
    return home


def load_ears():
    """Download the three models if needed (once), and warm them up. Without them the browser listens, as before."""
    global _silero, _smart_turn, _writer
    try:
        import onnxruntime
        import sherpa_onnx
    except ImportError:
        print("The ears are not installed, so the browser listens. Run:  uv sync --group voice")
        return False
    try:
        for name, (address, size) in SMALL_FILES.items():
            download(address, FOLDER / name, size)
        home = download_box(WRITER_FROM, WRITER, WRITER_SIZE)
    except (httpx.HTTPError, OSError) as error:
        print(f"Could not download the ears ({error!r}). The browser listens. Start me again to try again.")
        return False
    one = onnxruntime.SessionOptions()
    one.intra_op_num_threads = one.inter_op_num_threads = 1  # these two are tiny
    small = [onnxruntime.InferenceSession(str(FOLDER / name), one, ["CPUExecutionProvider"]) for name in SMALL_FILES]
    writer = sherpa_onnx.OfflineRecognizer.from_qwen3_asr(
        conv_frontend=str(home / "conv_frontend.onnx"),
        encoder=str(home / "encoder.int8.onnx"),
        decoder=str(home / "decoder.int8.onnx"),
        tokenizer=str(home / "tokenizer"),
        num_threads=min(6, os.cpu_count() or 4),
        hotwords=OUR_WORDS,
    )
    _silero, _smart_turn, _writer = *small, writer
    started = time.monotonic()
    write_down(np.zeros(3 * RATE, np.float32))
    sounds_finished(np.zeros(RATE, np.float32))
    print(f"The ears are ready. Three seconds of sound take {time.monotonic() - started:.1f} s.")
    return True


def ready():
    return _writer is not None


# ---------------------------------------------------------------
# THE THREE MODELS
# ---------------------------------------------------------------
class VoiceFinder:
    """Silero: how sure is it that these 32 ms are a human voice? It remembers what came before."""

    def __init__(self):
        self.memory = np.zeros((2, 1, 128), np.float32)
        self.last = np.zeros(64, np.float32)

    def __call__(self, sound):
        given = {"input": np.concatenate([self.last, sound])[None], "state": self.memory, "sr": np.array(RATE)}
        sure, self.memory = _silero.run(None, given)
        self.last = sound[-64:]
        return float(sure[0, 0])


def _filters():
    """80 filters that divide the sound into pitches like our ear does (the "mel" scale)."""
    low, step = (200 / 3, np.log(6.4) / 27)  # straight up to 1000 Hz, then each step is a bit wider
    marks = np.linspace(0, 15 + np.log(8) / step, 82)
    marks = np.where(marks < 15, marks * low, 1000 * np.exp(step * (marks - 15)))
    pitches = np.linspace(0, RATE / 2, 201)[:, None]
    up = (pitches - marks[:-2]) / (marks[1:-1] - marks[:-2])
    down = (marks[2:] - pitches) / (marks[2:] - marks[1:-1])
    return np.maximum(0, np.minimum(up, down)) * 2 / (marks[2:] - marks[:-2])


FILTERS = _filters()
WINDOW = np.hanning(401)[:-1]


def picture(sound):
    """Smart Turn does not get the sound itself, but a picture of the last 8 seconds: time x pitch."""
    sound = sound[-8 * RATE :]
    sound = np.pad(sound, (8 * RATE - len(sound), 0)).astype(np.float32)
    sound = (sound - sound.mean()) / np.sqrt(sound.var() + 1e-7)
    pieces = np.lib.stride_tricks.sliding_window_view(np.pad(sound.astype(float), 200, mode="reflect"), 400)[::160]
    strength = np.abs(np.fft.rfft(pieces * WINDOW)) ** 2
    image = np.log10(np.maximum(1e-10, strength @ FILTERS))[:-1].T
    return ((np.maximum(image, image.max() - 8) + 4) / 4).astype(np.float32)


def sounds_finished(sound):
    """Smart Turn: does the voice sound like the end of a sentence?"""
    return float(_smart_turn.run(None, {"input_features": picture(sound)[None]})[0][0, 0]) > FINISHED


def write_down(sound):
    """Qwen3-ASR: sound -> words. No words (only noise) gives an empty text."""
    text = _write(sound)
    if repeats_our_list(text):
        text = _write(sound, hotwords="")
    return machine_names(text)


def _write(sound, **options):
    with _one_at_a_time:
        stream = _writer.create_stream()
        # Without the language, a strong accent can come out in another alphabet
        for name, value in ({"language": "English"} | options).items():
            stream.set_option(name, value)
        stream.accept_waveform(RATE, sound)
        _writer.decode_stream(stream)
        return stream.result.text.strip()


def repeats_our_list(text):
    """When a sound is not clear, the model sometimes writes our whole word list instead of what it heard."""

    def plain(words):
        return " ".join(re.findall(r"\w+", words.lower()))

    ours = [plain(word) for word in OUR_WORDS.split(",")]
    return any(" ".join(ours[i : i + 3]) in plain(text) for i in range(len(ours) - 2))


def machine_names(text):
    """ "A H U zero two" -> "AHU-02", as it is written in our data."""

    def name(found):
        number = found[3].lower()
        return f"{found[1].replace(' ', '').upper()}-0{DIGITS.get(number, number)}"

    return MACHINE.sub(name, text)


# ---------------------------------------------------------------
# ONE LISTENER FOR EACH CALL
# ---------------------------------------------------------------
class Listener:
    """Gets the microphone sound piece by piece, and tells the browser what it heard:
        {"type": "voice"}                                somebody started to talk
        {"type": "heard", "text": ..., "done": false}     the words until now
        {"type": "heard", "text": ..., "done": true}      this was the end. Text can be empty: it was only noise

    With a name (named=True) it sleeps until it hears "Hey Nova". While it sleeps, it forgets every other word at once:
    nothing is sent to the browser, to the AI or to the screen. When it hears the name:
        {"type": "wake"}

    Time is counted in steps of sound, not with a clock, so a slow internet line does not cut you off."""

    def __init__(self, send, named=False, awake=False):
        self.send = send
        self.named = named
        self.asleep = named and not awake
        self.is_voice = VoiceFinder()
        self.rest = np.zeros(0, np.float32)
        self.before = deque(maxlen=BEFORE)
        self.worker = None
        self.spoke = 0  # counts every step with a voice
        self.turn = 0  # counts the finished turns
        self.last_heard = time.monotonic()
        self.clear()

    def clear(self):
        self.talking = False
        self.strong = self.quiet = 0
        self.sound = []  # the part that is not written down for good yet
        self.parts = []  # the parts that are
        self.looked = 0
        self.verdict = None  # after a pause: "finished" or "more comes"
        self.words = ""
        self.length = 0  # letters, the forgotten ones too
        self.called = False  # was the name in this turn?

    def sleep(self):
        """The conversation is over. Not possible while somebody is just talking to us."""
        if self.named and (self.asleep or not self.talking):
            self.asleep = True
            self.send({"type": "asleep"})

    def hear(self, raw):
        """raw = 16-bit numbers from the browser."""
        self.rest = np.concatenate([self.rest, np.frombuffer(raw, "<i2").astype(np.float32) / 32768])
        while len(self.rest) >= STEP:
            step, self.rest = self.rest[:STEP], self.rest[STEP:]
            self.one_step(step)

    def one_step(self, step):
        sure = self.is_voice(step)
        if not self.talking:
            self.before.append(step)
            self.strong = self.strong + 1 if sure > VOICE else max(0, self.strong - 1)
            if self.strong < START:
                return
            self.talking = True
            self.spoke += 1
            self.sound = list(self.before)
            self.before.clear()
            self.looked = len(self.sound) - LOOK + FIRST_LOOK
            if not self.asleep:
                self.send({"type": "voice"})
            return

        self.sound.append(step)
        self.last_heard = time.monotonic()
        if sure > STILL_VOICE:
            self.quiet = 0
            self.spoke += 1
            self.verdict = None  # you went on talking, so the old verdict is worth nothing
        else:
            self.quiet += 1

        busy = self.worker and not self.worker.done()
        if not busy:
            if len(self.sound) >= LONGEST or (len(self.sound) >= LONG and self.quiet >= PAUSE and not self.verdict):
                self.start_work(keep=True)
            elif (
                self.quiet >= PAUSE
                and not self.verdict
                or not self.quiet
                and LONG > len(self.sound) >= self.looked + LOOK
            ):
                self.start_work()
        silence_is_enough = self.quiet >= (END if self.verdict == "finished" else PATIENCE)
        if (self.verdict and silence_is_enough) or self.length > MOST_LETTERS:
            self.end()

    def end(self):
        if not self.asleep:
            self.send({"type": "heard", "text": self.words, "done": True})
        self.turn += 1  # work that is still running belongs to the past now
        self.clear()

    def start_work(self, keep=False):
        self.looked = len(self.sound)
        self.worker = asyncio.create_task(self.work(keep, pause=self.quiet >= PAUSE))

    async def work(self, keep, pause):
        """Runs beside the listening. So the ears stay open while the words are written."""
        size, spoke, turn = len(self.sound), self.spoke, self.turn
        sound = np.concatenate(self.sound)
        text = await asyncio.to_thread(write_down, sound)
        words = " ".join([*self.parts, text]).strip()
        finished = pause and await asyncio.to_thread(sounds_finished, sound)
        if turn != self.turn:
            return
        if words.lower().rstrip(".,?! …").split(" ")[-1] in MORE_COMES:
            finished = False
        if keep:  # this part is done. Go on with only the new sound
            self.parts = [words] if words else []
            self.sound = self.sound[size:]
            self.looked = len(self.sound)
        self.length = len(words)
        words = self.for_us(words)
        self.words = words
        if pause and spoke == self.spoke:  # still the same silence
            self.verdict = "finished" if finished or not words else "more comes"
        if words:
            self.send({"type": "heard", "text": words, "done": False})

    def for_us(self, words):
        """Only the words after the name. Asleep and no name: nothing."""
        if not self.named:
            return words
        calls = list(CALL.finditer(words))
        if calls and not self.called:
            self.called = True
            if self.asleep:
                self.asleep = False
                self.send({"type": "voice"})
            self.send({"type": "wake"})
        if calls:
            words = words[calls[-1].end() :]
        return "" if self.asleep else words

    async def finish(self):
        """The visitor pressed a button: do not wait for a silence, write down what is there."""
        await self.close()
        if self.sound:
            await self.work(keep=False, pause=False)
        self.end()

    async def close(self):
        if self.worker:
            await asyncio.wait([self.worker])
