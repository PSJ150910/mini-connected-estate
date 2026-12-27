"""Module 11 tests: the door to my own AI, the free conversation, and the text for the voice. No AI is needed.

Run with:  uv run python -m pytest -v tests/test_home_ai.py
"""

import json
import sys
from pathlib import Path

import httpx
import ollama
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "dashboard")]
import ask
import home_ai
import home_model
from speech_text import LONGEST_SPEECH, to_speech

HELLO = {"messages": [{"role": "user", "content": "Hello"}]}


@pytest.fixture
def door(tmp_path, monkeypatch):
    """The door with a test key, and a pretend Ollama behind it that writes down what it was asked."""
    monkeypatch.setattr(home_ai, "KEY_FILE", tmp_path / "key")
    asked = []

    def pretend(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": home_ai.MODEL}]})
        asked.append((request.url.path, json.loads(request.content)))
        lines = [{"message": {"role": "assistant", "content": w}, "done": False} for w in ("Hi", " there")]
        return httpx.Response(200, text="".join(json.dumps(line) + "\n" for line in lines))

    with TestClient(home_ai.app) as client:
        home_ai.app.state.ollama = httpx.AsyncClient(transport=httpx.MockTransport(pretend), base_url="http://ollama")
        client.asked = asked
        client.key = {"Authorization": f"Bearer {home_ai.my_key()}"}
        yield client
    assert home_ai._inside == 0 and not home_ai._card.locked()  # nobody is left in the queue


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "}])
def test_nobody_gets_in_without_the_key(door, header):
    assert door.get("/health", headers=header).status_code == 401
    assert door.post("/api/chat", json=HELLO, headers=header).status_code == 401
    assert door.asked == []


@pytest.mark.parametrize("path", ["/api/pull", "/api/delete", "/api/tags", "/api/generate", "/docs", "/openapi.json"])
def test_only_chat_exists(door, path):
    assert door.post(path, json={"model": "x"}, headers=door.key).status_code == 404
    assert door.asked == []


def test_the_visitor_cannot_choose_the_model_or_its_settings(door):
    question = HELLO | {"model": "other", "options": {"num_ctx": 999999}, "keep_alive": -1, "format": "json"}
    answer = door.post("/api/chat", json=question, headers=door.key)
    assert [json.loads(line)["message"]["content"] for line in answer.text.splitlines()] == ["Hi", " there"]
    path, sent = door.asked[0]
    assert path == "/api/chat" and sent["model"] == home_ai.MODEL and sent["options"]["num_ctx"] == home_ai.MEMORY
    assert sent["keep_alive"] == "60m" and "format" not in sent


@pytest.mark.parametrize(
    ("body", "status"),
    [("not json", 422), ("[]", 422), ('{"messages": []}', 422), ('{"messages": [{"role": "boss"}]}', 422),
     ("x" * (home_ai.LONGEST_TALK + 1), 413)],
)  # fmt: skip
def test_strange_requests_are_refused(door, body, status):
    assert door.post("/api/chat", content=body, headers=door.key).status_code == status
    assert door.asked == []


def test_a_full_queue_says_busy(door, monkeypatch):
    monkeypatch.setattr(home_ai, "QUEUE", 0)
    assert door.post("/api/chat", json=HELLO, headers=door.key).status_code == 503


def test_the_door_and_the_chat_use_the_same_settings():
    """With different settings Ollama loads the model again for every switch, which takes a minute."""
    assert home_ai.MODEL == ask.MODEL and home_ai.MEMORY == ask.MEMORY


@pytest.fixture
def pc(monkeypatch):
    """The website's side. pc["answer"] is what the PC says, or an error."""
    monkeypatch.setenv("HOME_AI_URL", "https://my-pc.example.ts.net/")
    monkeypatch.setenv("HOME_AI_KEY", "secret")
    monkeypatch.setitem(home_model._known, "until", 0.0)
    state = {"answer": httpx.Response(200), "asked": 0}

    def get(url, **_):
        assert url == "https://my-pc.example.ts.net/health"
        state["asked"] += 1
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return state["answer"]

    monkeypatch.setattr(home_model.httpx, "get", get)
    yield state
    home_model.look_again()


@pytest.mark.parametrize(
    ("answer", "awake"),
    [(httpx.Response(200), True), (httpx.Response(401), False), (httpx.ConnectError("off"), False),
     (httpx.ReadTimeout("slow"), False)],
)  # fmt: skip
def test_is_the_pc_awake(pc, answer, awake, capsys):
    pc["answer"] = answer
    assert home_model.is_awake() is awake and home_model.is_awake() is awake
    assert pc["asked"] == 1  # the second time it remembers
    assert "secret" not in capsys.readouterr().out


def test_the_pc_goes_before_the_cloud(pc, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    assert ask.who_answers() == "home"
    pc["answer"] = httpx.ConnectError("off")
    home_model.look_again()
    assert ask.who_answers() == "cloud"


def test_without_the_secrets_the_pc_is_never_asked(monkeypatch):
    monkeypatch.delenv("HOME_AI_URL", raising=False)
    assert not home_model.is_set() and not home_model.is_awake()


def fake_stream(monkeypatch, *words):
    def chat(stream=False, **_):
        assert stream
        return iter([ollama.ChatResponse(message=ollama.Message(role="assistant", content=w)) for w in words])

    monkeypatch.setattr(ollama, "chat", chat)


def test_the_answer_appears_word_by_word(monkeypatch):
    fake_stream(monkeypatch, "Hello", " Jas", "", "!")
    seen = []
    assert ask.ask("Hi", on_text=seen.append)["answer"] == "Hello Jas!"
    assert seen == ["Hello", "Hello Jas", "Hello Jas!"]


def test_dates_are_only_checked_when_it_is_about_the_campus(monkeypatch):
    fake_stream(monkeypatch, "India became independent on 15 August 1947.")
    assert ask.ask("When did India become independent?", on_text=print)["unproven"] == []
    fake_stream(monkeypatch, "It was serviced on 3 May 2026.")  # invented, without looking it up
    assert ask.ask("When was AHU-02 serviced?", on_text=print)["unproven"] == ["3 May 2026"]


@pytest.mark.parametrize(
    ("markdown", "speech"),
    [
        ("**AHU-02** was serviced on *14 August 2026*.", "AHU-02 was serviced on 14 August 2026."),
        ("- one\n- two", "one. two."),
        ("See [the report](https://x.y/z) 🎉", "See the report."),
        ("The Library is 27.9 °C", "The Library is 27.9 degrees."),
        ("Here:\n\n| a | b |\n|---|---|\n| 1 | 2 |", "Here: The table is on the screen."),
        ("the file my_file_name.py", "the file my_file_name.py."),
    ],
)
def test_answers_are_made_nice_to_hear(markdown, speech):
    assert " ".join(to_speech(markdown).split()) == speech


def test_a_long_answer_is_not_read_completely():
    speech = to_speech("This is a sentence. " * 100)
    assert len(speech) < LONGEST_SPEECH + 50 and speech.endswith("sentence. The rest is on the screen.")
