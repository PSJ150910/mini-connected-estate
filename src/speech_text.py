"""TEXT FOR THE EAR: make a written answer pleasant to hear, and cut it into sentences (Module 11)."""

import os
import re

LONGEST_SPEECH = 1500  # letters, about a minute and a half. Nobody wants to listen to a whole page
FIRST_PIECE = 25  # letters. The very first piece may stop at a comma, so the voice can start sooner
BREATH = re.compile(r"[,;:]\s|\s(?=(?:and|but|because|which|while|so that|where) )")  # places to take a breath
# A sentence ends at . ! ? with a space behind it, so "27.9" and "WO-1.pdf" stay in one piece. A line end counts too
END = re.compile(r"[.!?][\"')*]*\s+|\n+")
SHORT_WORDS = re.compile(
    r"(?:\b(?:Mr|Mrs|Ms|Dr|St|No|vs|approx|e\.g|i\.e)|^\s*\d+|\n\s*\d+)\.\s*$"
)  # not a sentence end

NAME = os.environ.get("TWIN_NAME", "Nova")  # "Hey Nova" wakes it up. A new name: test it, not every name is heard well
CALL = re.compile(rf"(?:\b(?:hey|hay|hi|hello|ok|okay)\b[\s,.!]*|^\W*){re.escape(NAME)}\b[\s,.!?]*", re.IGNORECASE)


def without_name(text):
    """Take "Hey Nova" away from the start of a question that did not come over the voice line."""
    called = CALL.match(text.strip())
    return (text.strip()[called.end() :] or "Hello") if called else text


def to_speech(markdown):
    """No stars, links or tables, and not too long."""
    lines = markdown.replace("```", "\n").splitlines()
    table = any(line.lstrip().startswith("|") for line in lines)
    text = clean("\n".join(lines))
    if len(text) > LONGEST_SPEECH:
        cut = text[:LONGEST_SPEECH]
        end = max(cut.rfind(mark) for mark in (". ", "! ", "? "))
        text = (cut[: end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + ".") + " The rest is on the screen."
    elif table:
        text = f"{text} The table is on the screen.".strip()
    return text


def clean(markdown):
    text = "\n".join(line for line in markdown.splitlines() if not line.lstrip().startswith("|"))
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [words](address) -> words
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(?:[-*+]|#+|>)\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`#]|(?<!\w)_|_(?!\w)", "", text)
    text = text.replace("°C", " degrees").replace("CO₂", "C O 2").replace("CO2", "C O 2")
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)  # no emojis
    parts = [line.strip() for line in text.splitlines() if line.strip()]
    text = " ".join(p if p[-1] in ".!?:;," else f"{p}." for p in parts)
    return re.sub(r"\s+", " ", text).strip()


class Sentences:
    """Gets the growing answer again and again, and gives back each new sentence once, as soon as it is complete."""

    def __init__(self):
        self.start_again()

    def start_again(self):
        self.used = 0  # letters of the answer that were given out already
        self.taken = ""
        self.spoken = 0
        self.full = False

    def changed(self, text):
        """The model started a different answer (for example it corrected a date)."""
        return not text.startswith(self.taken)

    def new(self, text, finished=False):
        found = []
        while not self.full:
            rest = text[self.used :]
            end = next((m.end() for m in END.finditer(rest) if not SHORT_WORDS.search(rest[: m.end()])), None)
            if end is None and not self.spoken:
                breath = BREATH.search(rest, FIRST_PIECE)
                end = breath.end() if breath else None
            if end is None:
                if not finished or not rest:
                    break
                end = len(rest)
            piece = rest[:end]
            if not self.spoken and re.search(r"\w\s$", piece) and "\n" not in piece and end < len(rest):
                piece = piece.rstrip() + ","  # it goes on, so the voice must not go down as at the end of a sentence
            self.used += end
            self.taken = text[: self.used]
            words = clean(piece)
            if not re.search(r"\w", words):  # only a line of a table, or a stripe
                continue
            if self.spoken + len(words) > LONGEST_SPEECH and self.spoken:
                self.full = True
                words = "The rest is on the screen."
            self.spoken += len(words)
            found.append(words)
        return found
