"""A BORROWED AI MODEL for the public website, which has no graphics card (Module 10).

On your laptop Ollama runs the model. On the website the same questions go over the internet to a company that
runs open AI models on its own computers and has a free plan. src/ask.py stays the same for both.

It is switched on by ONE secret, the key of one of the SERVICES below. The key is a password: it belongs in
Streamlit's Secrets box, never in the code, on GitHub or in a chat.

Free plans change often. If a model is retired, the optional setting CLOUD_MODELS replaces the list without new
code: names with a comma between them, best one first. CLOUD_URL does the same for the address.
"""

import json
import os
import time

import httpx
from ollama import Message

SERVICES = [  # the first one that has a key is used
    {
        "name": "Groq",
        "secret": "GROQ_API_KEY",
        "url": "https://api.groq.com/openai/v1",
        # Groq counts the free limit for each model, so when one is used up the next one takes over
        "models": "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b",
        "answers_a_day": 80,  # 100 requests a day for each model, and one answer needs 2 or 3
    },
    {
        "name": "OpenRouter",
        "secret": "OPENROUTER_API_KEY",
        "url": "https://openrouter.ai/api/v1",
        # Popular free models are often overloaded. The last name lets OpenRouter pick any free model that works.
        "models": "recursive/flint-v1.1:free,nvidia/nemotron-3.5-lightning:free,openrouter/free",
        "answers_a_day": 20,  # 50 requests a day for all models together
    },
]
LONGEST_WAIT = 40  # seconds. A slow model is skipped, so a visitor does not wait for minutes.
REST_WHEN_SLOW = 600  # seconds before we try a slow model again
LONGEST_ANSWER = 1500  # in tokens (a token is about 3/4 of a word). Long answers eat the free limit.
_rest_until = {}  # model -> the time when we may ask it again


class CloudBusy(Exception):
    """Every model is used up or overloaded. Waiting helps."""


class CloudRefused(Exception):
    """The models are not busy, but refused the question. Waiting does not help: read the log."""


class CloudKeyProblem(Exception):
    """The key is wrong or was deleted. Waiting does not help."""


def service():
    """The service that we have a key for, or None."""
    return next((s for s in SERVICES if os.environ.get(s["secret"], "").strip()), None)


def is_on():
    return service() is not None


def models():
    return [m.strip() for m in os.environ.get("CLOUD_MODELS", service()["models"]).split(",") if m.strip()]


def openai_format(talk):
    """Ollama and the OpenAI format write a conversation almost the same way. The difference: there, every
    tool call has an id, and the tool's result repeats that id."""
    messages, waiting = [], []
    for number, message in enumerate(talk):
        message = message if isinstance(message, dict) else message.model_dump(exclude_none=True)
        if message["role"] == "tool":
            messages.append({"role": "tool", "tool_call_id": waiting.pop(0), "content": message["content"]})
        elif message.get("tool_calls"):
            calls = [
                {
                    "id": f"call_{number}_{i}",
                    "type": "function",
                    "function": {
                        "name": call["function"]["name"],
                        "arguments": json.dumps(call["function"].get("arguments") or {}),
                    },
                }
                for i, call in enumerate(message["tool_calls"])
            ]
            waiting = [call["id"] for call in calls]
            messages.append({"role": "assistant", "content": message.get("content") or "", "tool_calls": calls})
        else:
            messages.append({"role": message["role"], "content": message.get("content") or ""})
    return messages


def ollama_format(reply):
    """The answer of the service, in the shape that src/ask.py expects."""
    calls = []
    for call in reply.get("tool_calls") or []:
        try:
            arguments = json.loads(call["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            arguments = {}
        arguments = arguments if isinstance(arguments, dict) else {}
        calls.append({"function": {"name": call["function"]["name"], "arguments": arguments}})
    return Message(role="assistant", content=reply.get("content") or "", tool_calls=calls or None)


def thinking(model):
    """Long thinking makes answers slower and uses up the free limit. Each model family has its own switch."""
    if service()["name"] == "OpenRouter":  # it translates this for every model
        return {"reasoning": {"effort": "low"}}
    if "gpt-oss" in model:
        return {"reasoning_effort": "low", "include_reasoning": False}
    if "qwen" in model:
        return {"reasoning_effort": "none"}
    return {}


def send(url, body, key):
    """Ask one model, and give up after LONGEST_WAIT seconds.

    httpx's own timeout is not enough. A service can send an empty sign of life every few seconds while the model
    is still thinking, and each of them starts httpx's clock again. So we also look at our own clock."""
    give_up = time.monotonic() + LONGEST_WAIT
    headers = {"Authorization": f"Bearer {key}"}
    with httpx.stream("POST", url, json=body, headers=headers, timeout=LONGEST_WAIT) as answer:
        parts = []
        for part in answer.iter_bytes():
            parts.append(part)
            if time.monotonic() > give_up:
                raise httpx.ReadTimeout("The model is too slow")
        return answer.status_code, answer.headers, b"".join(parts).decode("utf-8", "replace")


def chat(talk, tools=None):
    """Send the conversation to the first model that is free. Same job as ollama.chat()."""
    question = {"messages": openai_format(talk), "temperature": 0, "max_tokens": LONGEST_ANSWER}
    if tools:
        question["tools"] = [tool.model_dump(exclude_none=True) for tool in tools]
    url = os.environ.get("CLOUD_URL", service()["url"]).rstrip("/") + "/chat/completions"
    key = os.environ[service()["secret"]].strip()
    busy = False
    for model in models():
        if time.monotonic() < _rest_until.get(model, 0):
            busy = True
            continue
        try:
            status, headers, text = send(url, {"model": model, **question, **thinking(model)}, key)
            if status in (401, 403):
                raise CloudKeyProblem
            if status == 429:  # "too many requests": it says how many seconds to wait
                wait = headers.get("retry-after", "")
                _rest_until[model] = time.monotonic() + (float(wait) if wait.replace(".", "", 1).isdigit() else 60)
            if status == 200:
                return ollama_format(json.loads(text)["choices"][0]["message"])
            problem = f"{status} {text[:300]}"
            busy = busy or status in (429, 503)
        except httpx.TimeoutException as error:
            problem = repr(error)
            busy = True
            _rest_until[model] = time.monotonic() + REST_WHEN_SLOW
        except (httpx.TransportError, ValueError, LookupError) as error:  # no connection, or an unreadable answer
            problem = repr(error)
            busy = True
        # Any other problem (for example this model was retired): write it in the log and try the next model
        print(f"AI model {model} did not answer: {problem}")
    raise CloudBusy if busy else CloudRefused
