"""DOCUMENT SEARCH (RAG): find the right PDF by MEANING, not by exact words.

  1. Read the text of every PDF.
  2. An "embedding model" turns each text into 768 numbers. Similar meaning = similar numbers.
  3. Chroma (a free vector database, just a folder on disk) stores the numbers.
  4. A question becomes numbers too, and Chroma returns the closest documents.

Run with:  uv run python src/doc_search.py                      (build the index)
           uv run python src/doc_search.py "who made the lift"  (try a search)
"""

import hashlib
import os
import sys
from pathlib import Path

import chromadb
import ollama
import pdfplumber
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "data" / "raw" / "docs"
INDEX = Path(os.environ.get("DOC_INDEX", ROOT / "data" / "processed" / "doc_index"))
EMBED_MODEL = "nomic-embed-text"
TOO_FAR = 0.45  # 0 = same meaning, 1 = nothing in common. Further than this is not an answer.
FOOTER = "Sample document generated for"


def embed(texts, task):
    """nomic-embed-text wants to know if a text is a document or a question."""
    texts = [f"{task}: {t}" for t in texts]
    # num_gpu 0 = on the processor. The graphics card is full with the chat model (Module 11)
    return ollama.embed(model=EMBED_MODEL, input=texts, options={"num_gpu": 0})["embeddings"]


def read_documents():
    """Every PDF page as text, with the asset or building it belongs to (matched in Module 2)."""
    engine = create_engine(os.environ.get("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'twin.db'}"))
    with engine.connect() as db:
        links = {}
        names = {b: f"{b} {name}" for b, name in db.execute(text("SELECT id, name FROM building"))}
        for a, name, building in db.execute(text("SELECT id, name, building_id FROM asset")):
            names[a] = f"{a} {name}, {names[building]}"
        for file, entity in db.execute(text("SELECT document_id, entity_id FROM documentlink")):
            links.setdefault(file, []).append(names.get(entity, entity))
    engine.dispose()
    pages = []
    for path in sorted(DOCS.glob("*.pdf")):
        about = "; ".join(sorted(links.get(path.name, []))) or "not linked"
        with pdfplumber.open(path) as document:
            for number, page in enumerate(document.pages, start=1):
                lines = [w.strip() for w in (page.extract_text() or "").splitlines()]
                words = "\n".join(w for w in lines if w and not w.startswith(FOOTER))
                if words:
                    pages.append({"id": f"{path.name}#{number}", "file": path.name, "about": about, "text": words})
    return pages


def fingerprint():
    """Changes when a PDF is added, removed or edited, so we know when the index is out of date."""
    parts = [f"{p.name}:{hashlib.sha256(p.read_bytes()).hexdigest()}" for p in sorted(DOCS.glob("*.pdf"))]
    return hashlib.sha256("|".join([EMBED_MODEL, *parts]).encode()).hexdigest()


def open_index():
    """The ready index. Built the first time, and again whenever the PDFs change."""
    client = chromadb.PersistentClient(str(INDEX), settings=chromadb.Settings(anonymized_telemetry=False))
    now = fingerprint()
    names = [c.name for c in client.list_collections()]
    if "documents" in names:
        index = client.get_collection("documents", embedding_function=None)
        if (index.metadata or {}).get("fingerprint") == now:
            return index
        client.delete_collection("documents")
    pages = read_documents()
    # The PDF may only say "AHU Science Block". Adding our official name lets "AHU-03" find it too.
    numbers = embed([f"About: {p['about']}\n{p['text']}" for p in pages], "search_document")
    index = client.create_collection(
        "documents", metadata={"fingerprint": now}, embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
    )  # fmt: skip
    index.add(
        ids=[p["id"] for p in pages],
        embeddings=numbers,
        documents=[p["text"] for p in pages],
        metadatas=[{"file": p["file"], "about": p["about"]} for p in pages],
    )
    return index


def search(question, how_many=3):
    found = open_index().query(query_embeddings=embed([question], "search_query"), n_results=how_many)
    rows = zip(found["documents"][0], found["metadatas"][0], found["distances"][0], strict=True)
    return [
        {"file": m["file"], "about": m["about"], "text": t, "distance": round(d, 3)}
        for t, m, d in rows
        if d <= TOO_FAR
    ]


if __name__ == "__main__":
    print(f"The index holds {open_index().count()} pages. It is in {INDEX}")
    if len(sys.argv) > 1:
        for hit in search(" ".join(sys.argv[1:])):
            print(f"\n{hit['distance']}  {hit['file']}  (about {hit['about']})\n{hit['text']}")
