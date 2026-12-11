"""Make a NEW sample certificate PDF, to practise filing a renewal.

Run with, for example:
    uv run python src/make_sample_certificate.py "Fire Alarm Service Certificate" \\
        "Fire Alarm Control Panel, Teaching Block" 2026-12-09 6 inbox/FireAlarm_TeachingBlock_Dec2026.pdf

It draws the same layout as Module 1's certificates (src/make_documents.py).
In real life this PDF arrives by email from the contractor.
"""

import argparse
from pathlib import Path

import pandas as pd
from faker import Faker
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

fake = Faker("en_GB")


def make_certificate(path, doc_type, area, inspected, months, result="Satisfactory"):
    inspected = pd.Timestamp(inspected)
    due = inspected + pd.DateOffset(months=months)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(50, height - 70, doc_type.upper())
    pdf.setFont("Helvetica", 11)
    pdf.drawString(50, height - 95, f"Issued by: {fake.company()}")
    pdf.line(50, height - 105, width - 50, height - 105)
    lines = [
        f"Certificate No: {fake.bothify('??-#####').upper()}",
        "Site: Greenfield Academy, 12 School Lane",
        f"Equipment / Area: {area}",
        f"Date of inspection: {inspected:%d %B %Y}",
        f"Next inspection due: {due:%d %B %Y}",
        f"Result: {result}",
        f"Engineer: {fake.name()}",
    ]
    y = height - 140
    for line in lines:
        pdf.drawString(50, y, line)
        y -= 22
    pdf.setFont("Helvetica-Oblique", 9)
    pdf.drawString(
        50,
        60,
        "Sample document generated for the Mini Connected Estate learning project.",
    )
    pdf.save()
    return Path(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make a sample certificate PDF")
    parser.add_argument("doc_type", help='e.g. "Gas Safety Certificate"')
    parser.add_argument("area", help="what the certificate calls the asset")
    parser.add_argument("inspected", help="date of inspection, e.g. 2026-12-09")
    parser.add_argument("months", type=int, help="how many months it is valid")
    parser.add_argument("output", help="where to save the PDF")
    args = parser.parse_args()
    path = make_certificate(
        args.output, args.doc_type, args.area, args.inspected, args.months
    )
    print(f"Saved {path}")
