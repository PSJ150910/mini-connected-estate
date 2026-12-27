"""THE VOICES: the mouth of my own AI, with a menu of voices to choose from (Module 11). Used by voice_line.py.

Two free, open voice models run on the processor, because the graphics card is full with the big model:
    Kokoro      (Apache licence)    the most natural of the small ones. Its makers gave each voice a school grade
    Supertonic  (OpenRAIL licence)  the fastest, with ten more voices
The visitor's browser has voices too. Those are in the menu as well, but they do not need this program.

To add a Kokoro voice, add a line to VOICES. All its names: https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md
"""

import os
import threading
import time

import httpx
import numpy as np

from ears import FOLDER, download, download_box

KOKORO_FROM = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO = {"kokoro-v1.0.onnx": 325532387, "voices-v1.0.bin": 28214398}  # name: size in bytes
OLD = "kokoro-v1.0.int8.onnx"  # the small version from before. The full one is not slower, so it takes its place
SUPERTONIC = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
SUPERTONIC_FROM = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{SUPERTONIC}.tar.bz2"
SUPERTONIC_SIZE = 128774318
VOICES = {  # id: (name in the menu, model, the model's own name for it)
    "heart": ("Heart, warm American woman", "kokoro", "af_heart"),
    "bella": ("Bella, lively American woman", "kokoro", "af_bella"),
    "emma": ("Emma, British woman", "kokoro", "bf_emma"),
    "michael": ("Michael, American man", "kokoro", "am_michael"),
    "fenrir": ("Fenrir, strong American man", "kokoro", "am_fenrir"),
    "george": ("George, calm British man", "kokoro", "bm_george"),
    "alpha": ("Alpha, Hindi woman speaking English", "kokoro", "hf_alpha"),
    "omega": ("Omega, Hindi man speaking English", "kokoro", "hm_omega"),
    "f1": ("Woman, calm and low", "supertonic", 0),
    "f2": ("Woman, bright and cheerful", "supertonic", 1),
    "f3": ("Woman, news reader", "supertonic", 2),
    "f4": ("Woman, crisp and confident", "supertonic", 3),
    "f5": ("Woman, kind and gentle", "supertonic", 4),
    "m1": ("Man, lively and clear", "supertonic", 5),
    "m2": ("Man, deep and serious", "supertonic", 6),
    "m3": ("Man, business speaker", "supertonic", 7),
    "m4": ("Man, soft and friendly", "supertonic", 8),
    "m5": ("Man, warm storyteller", "supertonic", 9),
}
FIRST = os.environ.get("TWIN_VOICE", "heart")  # the voice for somebody who did not choose
EXAMPLE = "Hello! This is my voice. The Library is a little warm today. Shall I tell you why?"
LOUDNESS = 0.08  # all voices equally loud

_models = {}  # the models that are loaded
_one_at_a_time = threading.Lock()
_examples = {}


def _load_kokoro():
    from kokoro_onnx import Kokoro

    for name, size in KOKORO.items():
        download(KOKORO_FROM + name, FOLDER / name, size)
    model = Kokoro(*(str(FOLDER / name) for name in KOKORO))
    (FOLDER / OLD).unlink(missing_ok=True)

    def speak(text, name):
        return model.create(text, voice=name, lang="en-gb" if name.startswith("b") else "en-us")

    return speak


def _load_supertonic():
    import sherpa_onnx

    home = download_box(SUPERTONIC_FROM, SUPERTONIC, SUPERTONIC_SIZE)
    parts = {
        part: str(home / f"{part}.int8.onnx")
        for part in ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")
    }
    files = sherpa_onnx.OfflineTtsSupertonicModelConfig(
        **parts,
        tts_json=str(home / "tts.json"),
        unicode_indexer=str(home / "unicode_indexer.bin"),
        voice_style=str(home / "voice.bin"),
    )
    threads = min(6, os.cpu_count() or 4)
    model = sherpa_onnx.OfflineTts(
        sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(supertonic=files, num_threads=threads))
    )

    def speak(text, number):
        wish = sherpa_onnx.GenerationConfig()
        wish.sid, wish.num_steps, wish.extra = number, 5, {"lang": "en"}
        made = model.generate(text, wish)
        return np.asarray(made.samples, np.float32), made.sample_rate

    return speak


def load_voices():
    """Download the voices if needed (once), and warm them up. Without them the browser's own voice speaks."""
    for name, load in (("kokoro", _load_kokoro), ("supertonic", _load_supertonic)):
        try:
            _models[name] = load()
        except ImportError:
            print("The natural voices are not installed. Run:  uv sync --group voice")
            return
        except (httpx.HTTPError, OSError) as error:
            print(f"Could not download the voice model {name} ({error!r}). Start me again to try again.")
            continue
        voice = next(v for v, (_, model, _) in VOICES.items() if model == name)
        started = time.monotonic()
        raw, rate = sound("Hello, I am ready to talk with you.", voice)
        speed = len(raw) / 2 / rate / (time.monotonic() - started)
        print(f"The {name} voices are ready. They speak {speed:.1f} times faster than real time.")


def menu():
    """What the visitor can choose, the first one is the standard: [{"id": "heart", "name": "Heart, ..."}, ...]"""
    found = [{"id": v, "name": name} for v, (name, model, _) in VOICES.items() if model in _models]
    return sorted(found, key=lambda voice: voice["id"] != FIRST)


def pick(wanted):
    """The wish of the visitor, if we have that voice. "browser" = the browser speaks itself (None)."""
    choices = [voice["id"] for voice in menu()]
    if wanted == "browser" or not choices:
        return None
    return wanted if wanted in choices else choices[0]


def sound(text, voice):
    """Text -> (sound as 16-bit numbers, how many of them for each second)."""
    _, model, own_name = VOICES[voice]
    with _one_at_a_time:
        samples, rate = _models[model](text, own_name)
    peak, power = np.abs(samples).max(initial=0), np.sqrt(np.mean(np.square(samples))) if len(samples) else 0
    if power:
        samples = samples * min(LOUDNESS / power, 0.95 / peak)
    return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes(), rate


def example(voice):
    """A short example of a voice. Made once, then remembered."""
    if voice not in _examples:
        _examples[voice] = sound(EXAMPLE, voice)
    return _examples[voice]
