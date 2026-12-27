"""TICKETS FOR THE VOICE LINE (Module 11).

The visitor's browser talks straight to my PC, because every detour costs time. But the secret key must never go to
a browser: everybody can read what is there. So the website, which has the key, signs a ticket, like a cinema
ticket with a stamp. It works for a short time and for talking only. Without the key nobody can make or change one.
"""

import base64
import hashlib
import hmac
import json
import time

GOOD_FOR = 15 * 60  # seconds


def _stamp(text, key):
    return hmac.new(key.encode(), b"voice ticket:" + text.encode(), hashlib.sha256).hexdigest()


def make(key, **facts):
    facts["until"] = int(time.time()) + GOOD_FOR
    text = base64.urlsafe_b64encode(json.dumps(facts).encode()).decode()
    return f"{text}.{_stamp(text, key)}"


def read(ticket, key):
    """The facts on the ticket, or None when it is false or too old."""
    text, _, stamp = str(ticket).partition(".")
    if not hmac.compare_digest(stamp.encode(), _stamp(text, key).encode()):
        return None
    facts = json.loads(base64.urlsafe_b64decode(text))
    return facts if facts["until"] > time.time() else None
