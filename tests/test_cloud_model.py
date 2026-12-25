"""Module 10 tests: the borrowed AI model of the public website. No key, no internet and no AI are needed.

Run with:  uv run python -m pytest -v tests/test_cloud_model.py
"""

import json
import sys
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "dashboard")]
import fair_use

import ask
import cloud_model
import doc_words
import twin_tools

TOOL_CALL = {"role": "assistant", "content": None, "tool_calls": [
    {"id": "abc", "type": "function", "function": {"name": "repair_history", "arguments": '{"name": "AHU-02"}'}}]}  # fmt: skip


@pytest.fixture
def service(monkeypatch):
    """A pretend Groq. Put its answers in `service.replies`, and read what it was asked in `service.asked`."""

    class Service:
        def __init__(self):
            self.replies, self.asked = [], []

        def send(self, url, body, key):
            self.asked.append({"url": url, "key": key, **body})
            status, message, *extra = self.replies.pop(0)
            if status == "slow":
                raise httpx.ReadTimeout("slow")
            answer = {"choices": [{"message": message}]} if status == 200 else {"error": {"message": "no"}}
            return status, extra[0] if extra else {}, json.dumps(answer)

    pretend = Service()
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("CLOUD_MODELS", raising=False)
    monkeypatch.delenv("CLOUD_URL", raising=False)
    monkeypatch.setattr(cloud_model, "_rest_until", {})
    monkeypatch.setattr(cloud_model, "send", pretend.send)
    return pretend


def test_without_a_key_nothing_goes_to_the_internet(monkeypatch):
    for service in cloud_model.SERVICES:
        monkeypatch.delenv(service["secret"], raising=False)
    assert not cloud_model.is_on()


def test_another_key_switches_to_another_service(service, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    monkeypatch.setenv("OPENROUTER_API_KEY", "other-key")
    service.replies = [(200, {"role": "assistant", "content": "ok"})]
    cloud_model.chat([{"role": "user", "content": "hello"}])
    asked = service.asked[0]
    assert asked["url"].startswith("https://openrouter.ai/") and asked["key"] == "other-key"
    assert all(m.endswith((":free", "/free")) for m in cloud_model.models())  # never a paid model


def test_only_the_cloud_models_may_write_tables(service, monkeypatch):
    assert "Markdown table" in ask.system_prompt(None)
    monkeypatch.delenv("GROQ_API_KEY")
    assert "No tables" in ask.system_prompt(None)


def test_a_whole_question_with_a_tool(service, monkeypatch):
    facts = {"found": True, "jobs": ["WO-1 was completed on 14 August 2026"], "sources": [{"label": "x", "path": "/"}]}
    monkeypatch.setitem(ask.BY_NAME, "repair_history", lambda name: facts)
    service.replies = [(200, TOOL_CALL), (200, {"role": "assistant", "content": "On 14 August 2026 (WO-1)."})]
    result = ask.ask("When was AHU-02 last serviced?")
    assert result["answer"] == "On 14 August 2026 (WO-1)."
    assert result["steps"][0]["arguments"] == {"name": "AHU-02"}
    assert not result["unproven"] and not result["mixed"]
    assert service.asked[0]["key"] == "test-key" and len(service.asked[0]["tools"]) == 8
    call, answer = service.asked[1]["messages"][-2:]
    assert call["tool_calls"][0]["id"] == answer["tool_call_id"]  # the service refuses a result without its id
    assert "14 August 2026" in answer["content"] and "sources" not in answer["content"]


def test_a_used_up_model_hands_over_and_rests(service):
    fine = {"role": "assistant", "content": "ok"}
    service.replies = [(429, None, {"retry-after": "30"}), (200, fine), (200, fine)]
    cloud_model.chat([{"role": "user", "content": "hello"}])
    cloud_model.chat([{"role": "user", "content": "hello"}])
    first, second, _ = cloud_model.models()
    assert [a["model"] for a in service.asked] == [first, second, second]


def test_a_slow_model_is_skipped_next_time(service):
    fine = {"role": "assistant", "content": "ok"}
    service.replies = [("slow", None), (200, fine), (200, fine)]
    cloud_model.chat([{"role": "user", "content": "hello"}])
    cloud_model.chat([{"role": "user", "content": "hello"}])
    first, second, _ = cloud_model.models()
    assert [a["model"] for a in service.asked] == [first, second, second]


def test_signs_of_life_do_not_make_us_wait_for_ever(monkeypatch):
    """A real little web server that sends a space every 0.05 s, like a model that thinks for a long time."""

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(100):  # 5 seconds
                    self.wfile.write(b" ")
                    time.sleep(0.05)
            except OSError:  # we hung up, as we should
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(cloud_model, "LONGEST_WAIT", 0.5)
    start = time.monotonic()
    with pytest.raises(httpx.ReadTimeout):
        cloud_model.send(f"http://127.0.0.1:{server.server_port}/", {}, "test-key")
    assert time.monotonic() - start < 2
    server.shutdown()


def test_all_models_used_up(service):
    service.replies = [(429, None), (413, None), (503, None)]
    with pytest.raises(cloud_model.CloudBusy):
        cloud_model.chat([{"role": "user", "content": "hello"}])


def test_a_refusal_is_not_called_busy(service, capsys):
    """For example all models were retired: waiting does not help, and the log must say why."""
    service.replies = [(404, None), (404, None), (400, None)]
    with pytest.raises(cloud_model.CloudRefused):
        cloud_model.chat([{"role": "user", "content": "hello"}])
    log = capsys.readouterr().out
    assert "404" in log and "test-key" not in log


def test_a_wrong_key_is_not_called_busy(service):
    service.replies = [(401, None)]
    with pytest.raises(cloud_model.CloudKeyProblem):
        cloud_model.chat([{"role": "user", "content": "hello"}])


def test_broken_arguments_do_not_stop_the_chat():
    call = {"function": {"name": "data_quality", "arguments": "{not json"}}
    assert cloud_model.ollama_format({"tool_calls": [call]}).tool_calls[0].function.arguments == {}


@pytest.mark.parametrize(
    ("question", "file"),
    [("make and model of the boilers", "Boiler_manual_Evomax.pdf"), ("who made the elevator?", "Lift_OM_Manual.pdf"),
     ("manufacturer of AHU-03", "AHU3_manual.pdf"), ("solar panels", "Solar PV handover pack.pdf")],
)  # fmt: skip
def test_word_search_finds_the_right_pdf(service, question, file):
    assert twin_tools.search_documents(question)["documents"][0]["file"] == file


def test_word_search_can_find_nothing(service):
    assert not twin_tools.search_documents("cricket score")["found"]


def test_every_pdf_is_in_the_saved_text():
    """If this fails, a PDF was added or removed: run  uv run python src/doc_words.py"""
    saved = {page["file"] for page in json.loads(doc_words.PAGES.read_text(encoding="utf-8"))}
    assert saved == {path.name for path in (ROOT / "data" / "raw" / "docs").glob("*.pdf")}


def test_fair_use_limits(monkeypatch):
    limit = fair_use.FairUse(day_limit=2)
    assert "this visit" in limit.take(fair_use.VISITOR_LIMIT)
    assert limit.take(0) is None and limit.take(1) is None
    assert "today" in limit.take(0)
    limit.give_back()
    assert limit.take(0) is None
    monkeypatch.setattr(fair_use, "today", lambda: date(2099, 1, 1))
    assert limit.take(0) is None  # a new day starts at zero


def test_a_repeated_question_is_remembered_until_tomorrow(monkeypatch):
    limit = fair_use.FairUse(day_limit=2)
    limit.remember("When was AHU-02 last serviced?", "11:00", {"answer": "yes"})
    assert limit.remembered("when was  ahu-02 last serviced", "11:00") == {"answer": "yes"}
    assert limit.remembered("when was ahu-02 last serviced", "12:00") is None  # another moment, another answer
    monkeypatch.setattr(fair_use, "today", lambda: date(2099, 1, 1))
    assert limit.remembered("When was AHU-02 last serviced?", "11:00") is None
