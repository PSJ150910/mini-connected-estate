"""Module 11 tests: the ears. The three models are pretend ones, so no download and no microphone are needed.

A loud step of sound means "voice", a quiet one means "silence". Run with:
    uv run python -m pytest -v tests/test_ears.py
"""

import asyncio
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import ears


@pytest.fixture
def talk(monkeypatch):
    """talk([(voice?, seconds), ...]) plays this to a Listener and gives back what it told the browser."""
    pretend = {"words": lambda sound: f"{np.count_nonzero(sound) / ears.RATE:.1f} seconds", "finished": True}
    monkeypatch.setattr(ears, "VoiceFinder", lambda: lambda step: float(np.abs(step).max() > 0.1))
    monkeypatch.setattr(ears, "write_down", lambda sound: pretend["words"](sound))
    monkeypatch.setattr(ears, "sounds_finished", lambda sound: pretend["finished"])

    def play(*pieces, button=False):
        async def run():
            told = []
            listener = ears.Listener(told.append)
            for voice, seconds in pieces:
                for _ in range(round(seconds * ears.RATE / 1024)):
                    listener.hear(np.full(1024, 9000 if voice else 0, "<i2").tobytes())
                    if listener.worker:
                        await listener.worker
            if button:
                await listener.finish()
            return told

        return asyncio.run(run())

    play.pretend = pretend
    return play


def turns(told):
    return [m["text"] for m in told if m["type"] == "heard" and m["done"]]


def test_a_finished_sentence_ends_after_a_short_silence(talk):
    told = talk((False, 1), (True, 2), (False, 0.7))
    assert told[0] == {"type": "voice"}
    assert len(turns(told)) == 1
    assert any(m["type"] == "heard" and not m["done"] for m in told)  # the words are shown while you talk


def test_a_pause_to_think_does_not_cut_you_off(talk):
    talk.pretend["finished"] = False
    told = talk((True, 1), (False, 2), (True, 1), (False, 2))
    assert turns(told) == []  # still waiting, also after 2 seconds of silence, twice
    assert turns(talk((True, 1), (False, 3))) == ["1.0 seconds"]  # but not forever


def test_the_last_word_shows_that_more_comes(talk):
    talk.pretend["words"] = lambda sound: "I want to know, um,"
    assert turns(talk((True, 1), (False, 1.5))) == []


def test_clicks_are_not_a_voice(talk):
    assert talk(*[(True, 0.13), (False, 0.3)] * 10) == []


def test_a_voice_without_words_is_nothing(talk):
    talk.pretend["words"] = lambda sound: ""
    assert turns(talk((True, 1), (False, 1))) == [""]


def test_a_long_talk_is_complete(talk):
    def seconds(told):
        return sum(float(n) for n in turns(told)[0].split() if n != "seconds")

    talk.pretend["finished"] = False
    assert seconds(talk(*[(True, 3), (False, 0.4)] * 5, (False, 3))) == pytest.approx(15, abs=0.5)
    assert seconds(talk((True, 50), (False, 3))) == pytest.approx(50, abs=0.5)  # without any pause


def test_the_button_does_not_wait_for_silence(talk):
    assert turns(talk((True, 1), button=True)) == ["1.0 seconds"]
    assert turns(talk((False, 1), button=True)) == [""]


def test_machine_names():
    assert ears.machine_names("When was A H U zero two serviced?") == "When was AHU-02 serviced?"
    assert ears.machine_names("AHU02 and ahu-01") == "AHU-02 and AHU-01"
    assert ears.machine_names("You owe me one or two") == "You owe me one or two"


def test_the_picture_for_smart_turn():
    tone = np.sin(2 * np.pi * 1000 * np.arange(ears.RATE) / ears.RATE)
    image = ears.picture(tone)
    assert image.shape == (80, 800) and image.dtype == np.float32
    assert image[:, 750].argmax() == pytest.approx(27, abs=2)  # 1000 Hz is here
    assert image[:, 750].max() > image[:, 100].max()  # the sound is at the end, the silence before it


def test_a_broken_download_is_noticed(tmp_path, monkeypatch):
    import httpx

    pretend = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"half")))
    monkeypatch.setattr(ears.httpx, "stream", pretend.stream)
    with pytest.raises(OSError, match="not complete"):
        ears.download("http://x/model", tmp_path / "model", 8)
    assert not (tmp_path / "model").exists()
    ears.download("http://x/model", tmp_path / "model", 4)
    assert (tmp_path / "model").read_bytes() == b"half"
