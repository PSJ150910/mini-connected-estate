"""DOCUMENT SEARCH BY WORDS, for the public website (Module 10).

On your laptop src/doc_search.py searches by meaning. That needs Ollama, the database and a lot of memory, and
the free website has none of them. So the text of the PDFs is saved in one small file, and here we count which
documents share the most words with the question. A rare word ("lift") counts more than a common one ("block").

Run this again when a PDF changes (it needs data/twin.db):  uv run python src/doc_words.py
"""

import json
import math
import re
from pathlib import Path

PAGES = Path(__file__).resolve().parent.parent / "data" / "doc_pages.json"
SKIP = {  # words that do not help to find a document
    "a", "about", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for", "from", "has",
    "have", "how", "i", "in", "is", "it", "its", "make", "model", "me", "my", "no", "of", "on", "or", "our",
    "that", "the", "their", "them", "there", "these", "this", "to", "was", "we", "were", "what", "when",
    "where", "which", "who", "whose", "why", "with", "you", "your", "greenfield", "academy", "document",
    "documents", "pdf",
}  # fmt: skip
SAME = {"elevator": "lift", "solar": "pv", "electrical": "eicr", "manufacturer": "manual", "made": "manual"}


def words(text):
    """'Who made the boilers?' -> {'manual', 'boiler'}"""
    found = set()
    for word in re.findall(r"[a-z]+-\d+|[a-z0-9]+", text.lower()):
        if word not in SKIP:
            word = word if len(word) < 4 or word.endswith("ss") else word.removesuffix("s")
            found.add(SAME.get(word, word))
    return found


def search(question, how_many=3):
    """The documents that fit best, in the same form as doc_search.search()"""
    pages = json.loads(PAGES.read_text(encoding="utf-8"))
    bags = [words(f"{p['file']} {p['about']} {p['text']}") for p in pages]
    asked = words(question)
    value = {w: math.log(1 + len(bags) / n) for w in asked if (n := sum(w in bag for bag in bags))}
    points = [sum(value[w] for w in value if w in bag) for bag in bags]
    best = sorted(range(len(pages)), key=lambda i: -points[i])[:how_many]
    return [{key: pages[i][key] for key in ("file", "about", "text")} for i in best if points[i] > 0]


if __name__ == "__main__":
    from doc_search import read_documents

    rows = [{key: page[key] for key in ("file", "about", "text")} for page in read_documents()]
    PAGES.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved the text of {len(rows)} pages in {PAGES}")
