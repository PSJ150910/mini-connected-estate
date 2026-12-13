"""DOCUMENT EXTRACTION: read the facts out of each PDF certificate automatically.

Run with:  uv run python src/extract_certificates.py
Shows:     what was read from every PDF, and anything that could not be read

How it works:
  1. pdfplumber turns the PDF page into plain text.
  2. REGULAR EXPRESSIONS (patterns) find each fact in that text.
     r"Date of inspection:\\s*(.+)" means: find the words "Date of inspection:",
     skip any spaces (\\s*), then CAPTURE (...) everything (.+) up to the end of the line.
  3. Dates are turned from "08 September 2026" into real dates a computer can compare.
  4. A SHA-256 fingerprint of the file is taken: change one byte of the PDF
     and the fingerprint changes completely. That proves later that nobody swapped it.
"""

import hashlib
import re
import sys
from pathlib import Path

import pandas as pd
import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compliance import DOCS_FOLDER, classify, load_types

# One pattern per fact. (?i) = ignore upper/lower case. (?m) = ^ and $ work per line.
PATTERNS = {
    "issuer": r"(?im)^Issued by:\s*(.+)$",
    "cert_no": r"(?im)^Certificate No:?\s*(.+)$",
    "site": r"(?im)^Site:\s*(.+)$",
    "area_text": r"(?im)^Equipment / Area:\s*(.+)$",
    "issued": r"(?im)^Date of inspection:\s*(.+)$",
    "expires_printed": r"(?im)^Next inspection due:\s*(.+)$",
    "result": r"(?im)^Result:\s*(.+)$",
    "engineer": r"(?im)^Engineer:\s*(.+)$",
}
MUST_HAVE = [
    "cert_no",
    "area_text",
    "issued",
    "result",
]  # a certificate without these is not proof
OUR_SITE = "Greenfield Academy"


def read_pdf_text(path):
    """All the text on every page of the PDF, as one string."""
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def to_date(value):
    """'08 September 2026' -> 2026-09-08. dayfirst=True because this is a UK document."""
    if not value:
        return None
    parsed = pd.to_datetime(value, dayfirst=True, errors="coerce")
    return None if pd.isna(parsed) else parsed.normalize()


def parse_certificate(page_text):
    """Turn the text of one certificate into a dictionary of facts, plus warnings."""
    lines = [line.strip() for line in page_text.splitlines() if line.strip()]
    facts = {"title": lines[0].title() if lines else ""}
    for field, pattern in PATTERNS.items():
        found = re.search(pattern, page_text)
        facts[field] = found.group(1).strip() if found else ""

    warnings = [
        f"no {field.replace('_', ' ')} found" for field in MUST_HAVE if not facts[field]
    ]
    for field in ["issued", "expires_printed"]:
        raw = facts[field]
        facts[field] = to_date(raw)
        if raw and facts[field] is None:
            warnings.append(f"could not read the date '{raw}'")
    if facts["site"] and OUR_SITE.lower() not in facts["site"].lower():
        warnings.append(f"site is '{facts['site']}', not {OUR_SITE}")
    if facts["issued"] is not None and facts["issued"] > pd.Timestamp.today():
        warnings.append("inspection date is in the future")
    facts["warnings"] = "; ".join(warnings)
    return facts


def fingerprint(path):
    """SHA-256 of the file's bytes: a 64-character 'fingerprint'."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def extract(path, types):
    """Everything we need from one PDF file."""
    facts = parse_certificate(read_pdf_text(path))
    facts["id"] = Path(path).name
    facts["compliance_type"] = classify(facts["title"], types)
    facts["file_sha256"] = fingerprint(path)
    return facts


if __name__ == "__main__":
    types = load_types()
    rows = [extract(path, types) for path in sorted(DOCS_FOLDER.glob("*.pdf"))]
    table = pd.DataFrame(rows)
    certs = table[table["compliance_type"].notna()]
    others = table[table["compliance_type"].isna()]

    print(f"Read {len(table)} PDFs: {len(certs)} compliance certificates, "
          f"{len(others)} other documents (manuals)\n")  # fmt: skip
    show = certs[
        ["id", "compliance_type", "issued", "expires_printed", "result"]
    ].copy()
    for column in ["issued", "expires_printed"]:
        show[column] = show[column].dt.strftime("%d %b %Y")
    print(show.to_string(index=False))
    print("\nNot certificates (no compliance type matched):")
    for row in others.itertuples():
        print(f"  {row.id:32} '{row.title}'")
    problems = certs[certs["warnings"] != ""]
    print(f"\nCertificates with reading problems: {len(problems)}")
    for row in problems.itertuples():
        print(f"  {row.id}: {row.warnings}")
