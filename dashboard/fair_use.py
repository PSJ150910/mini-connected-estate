"""FAIR USE: one busy visitor must not eat the free AI limit of everybody (Module 10).

Three simple rules for the public website:
  1. An answer is remembered for the rest of the day, so a repeated question costs nothing.
  2. One visitor gets VISITOR_LIMIT new answers in one visit.
  3. All visitors together get a number of new answers a day that fits the free AI service.
"""

import re
from datetime import UTC, datetime
from threading import Lock

VISITOR_LIMIT = 10
LONGEST_QUESTION = 300  # letters


def today():
    return datetime.now(UTC).date()


class FairUse:
    """One object, shared by all visitors. The lock is there because visitors ask at the same moment."""

    def __init__(self, day_limit):
        self.day_limit = day_limit
        self.lock = Lock()
        self.day, self.used, self.answers = today(), 0, {}

    def _new_day(self):
        if self.day != today():
            self.day, self.used, self.answers = today(), 0, {}

    @staticmethod
    def _name(question, moment):
        return " ".join(re.findall(r"[\w-]+", question.lower())), str(moment)

    def remembered(self, question, moment):
        with self.lock:
            self._new_day()
            return self.answers.get(self._name(question, moment))

    def remember(self, question, moment, result):
        with self.lock:
            self._new_day()
            self.answers[self._name(question, moment)] = result

    def take(self, visitor_used):
        """Take one answer from today's limit. Returns None if that is fine, otherwise the reason why not."""
        with self.lock:
            self._new_day()
            if visitor_used >= VISITOR_LIMIT:
                return f"You have used your {VISITOR_LIMIT} free questions for this visit."
            if self.used >= self.day_limit:
                return "All free questions for today are used up. Please come back tomorrow."
            self.used += 1
            return None

    def give_back(self):
        """The AI did not answer, so this question should not count."""
        with self.lock:
            self.used = max(0, self.used - 1)
