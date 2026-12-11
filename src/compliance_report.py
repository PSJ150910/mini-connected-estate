"""THE COMPLIANCE REPORT: register, estate-wide matrix and expiry list.

Run with:  uv run python src/compliance_report.py
           uv run python src/compliance_report.py --as-of 2026-11-23 --days 60
Creates:   reports/compliance_register.csv   (one row per check per asset/building)
           reports/compliance_matrix.html    (colour matrix, hover a cell for details)
           reports/compliance_matrix.png     (the same matrix as a picture)
"""

import argparse
import html
import sys
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw pictures without opening a window
import matplotlib.pyplot as plt
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compliance import (
    STATUS_LABEL,
    build_register,
    building_scores,
    expiring,
    matrix,
    read_tables,
)

# Status colours (fixed meaning, always shown WITH a word, never colour alone)
COLOURS = {
    "in_date": ("#0aac23", "#ffffff"),  # (cell colour, text colour)
    "due_soon": ("#fbb315", "#0b0b0b"),
    "overdue": ("#f18a59", "#0b0b0b"),
    "missing": ("#dc3c3d", "#ffffff"),
    "n/a": ("#f1f1f1", "#6b6b6b"),
}
ICON = {"in_date": "✓", "due_soon": "◷", "overdue": "!", "missing": "✕", "n/a": ""}
LABEL = {**STATUS_LABEL, "n/a": "n/a"}


def cell_details(register, building_id, code):
    items = register[
        (register["building_id"] == building_id) & (register["compliance_type"] == code)
    ]
    lines = []
    for r in items.itertuples():
        due = "no certificate" if pd.isna(r.due) else f"due {r.due:%d %b %Y}"
        lines.append(f"{r.entity_id}: {LABEL[r.status]}, {due}")
    return "\n".join(lines)


def write_html(grid, register, types, buildings, scores, as_of, path):
    names = types.set_index("code")["name"]
    building_names = buildings.set_index("id")["name"]
    head = "".join(f"<th>{html.escape(names[c])}</th>" for c in grid.columns)
    body = ""
    for b in grid.index:
        cells = ""
        for code in grid.columns:
            status = grid.loc[b, code]
            fill, ink = COLOURS[status]
            tip = html.escape(
                cell_details(register, b, code) or "nothing here needs this check"
            )
            cells += (
                f'<td style="background:{fill};color:{ink}" title="{tip}">'
                f"{ICON[status]} {LABEL[status]}</td>"
            )
        score = scores.loc[b, "compliance_%"]
        body += f"<tr><th>{html.escape(building_names[b])}</th>{cells}<td class=score>{score:.0f}%</td></tr>"
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Compliance matrix</title>
<style>
 body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; margin: 32px; color: #0b0b0b; }}
 table {{ border-collapse: separate; border-spacing: 2px; }}
 th {{ font-weight: 600; font-size: 13px; padding: 6px 10px; text-align: left; }}
 thead th {{ max-width: 110px; vertical-align: bottom; }}
 td {{ font-size: 13px; padding: 10px 12px; border-radius: 4px; white-space: nowrap; cursor: default; }}
 td.score {{ font-variant-numeric: tabular-nums; font-weight: 600; text-align: right; }}
 p {{ color: #555; font-size: 13px; }}
</style></head><body>
<h2>Greenfield Academy: compliance matrix</h2>
<p>Status on {as_of:%d %B %Y}. Each cell shows the worst item in that building. Hover a cell for the assets behind it.
Due soon = within 30 days.</p>
<table><thead><tr><th></th>{head}<th>Compliant</th></tr></thead><tbody>{body}</tbody></table>
</body></html>"""
    path.write_text(page, encoding="utf-8")


def write_png(grid, types, buildings, scores, as_of, path):
    names = types.set_index("code")["name"]
    building_names = buildings.set_index("id")["name"]
    rows, cols = grid.shape
    fig, ax = plt.subplots(figsize=(1.55 * cols + 3.2, 0.8 * rows + 1.9), dpi=200)
    for i, b in enumerate(grid.index):
        for j, code in enumerate(grid.columns):
            status = grid.loc[b, code]
            fill, ink = COLOURS[status]
            ax.add_patch(
                plt.Rectangle((j + 0.03, i + 0.05), 0.94, 0.9, color=fill, lw=0)
            )
            ax.text(j + 0.5, i + 0.5, LABEL[status], ha="center", va="center", color=ink,
                    fontsize=9, fontweight="bold" if status in ("missing", "overdue") else None)  # fmt: skip
        ax.text(cols + 0.15, i + 0.5, f"{scores.loc[b, 'compliance_%']:.0f}%", va="center",
                fontsize=10, fontweight="bold")  # fmt: skip
    ax.set_xlim(0, cols + 0.8)
    ax.set_ylim(rows, 0)
    ax.set_xticks([j + 0.5 for j in range(cols)])
    ax.set_xticklabels([names[c].replace(" (EICR)", "\n(EICR)").replace(" ", "\n", 1)
                        for c in grid.columns], fontsize=8)  # fmt: skip
    ax.xaxis.tick_top()
    ax.set_yticks([i + 0.5 for i in range(rows)])
    ax.set_yticklabels([building_names[b] for b in grid.index], fontsize=9)
    ax.text(cols + 0.15, -0.15, "Compliant", fontsize=8, va="bottom")
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)
    fig.suptitle(f"Greenfield Academy compliance matrix, {as_of:%d %b %Y}", x=0.02, ha="left",
                 fontsize=12, fontweight="bold")  # fmt: skip
    fig.text(0.02, 0.02, "Each cell = worst item in that building. Due soon = within 30 days. "
             "Mini Connected Estate learning project, sample data.", fontsize=7, color="#555")  # fmt: skip
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description="Compliance register and matrix")
    parser.add_argument(
        "--as-of", default=str(date.today()), help="the date to judge on"
    )
    parser.add_argument(
        "--days", type=int, default=30, help="expiring within this many days"
    )
    args = parser.parse_args()
    as_of = pd.Timestamp(args.as_of)

    tables = read_tables()
    register = build_register(tables, as_of)
    grid = matrix(register, tables["types"], tables["buildings"])
    scores = building_scores(register)

    print(f"COMPLIANCE REGISTER on {as_of:%d %b %Y}: {len(register)} required checks\n")
    print(register["status"].map(LABEL).value_counts().to_string(), "\n")
    show = register[register["status"] != "in_date"][
        [
            "building_id",
            "entity_id",
            "compliance_type",
            "certificate",
            "due",
            "days_left",
            "status",
        ]
    ].copy()
    show["due"] = show["due"].dt.strftime("%d %b %Y").fillna("-")
    show["days_left"] = show["days_left"].map(
        lambda d: "-" if pd.isna(d) else f"{int(d)}"
    )
    print("Needs action:")
    print(show.fillna("-").to_string(index=False), "\n")

    print("ESTATE MATRIX (worst status per building and check):")
    print(grid.map(lambda s: LABEL[s]).to_string(), "\n")
    print(scores.to_string(), "\n")

    soon = expiring(register, args.days)
    print(f"Expiring in the next {args.days} days: {len(soon)}")
    for r in soon.itertuples():
        print(
            f"  {r.entity_id:8} {r.type_name:35} due {r.due:%d %b %Y}  ({r.days_left} days)"
        )

    Path("reports").mkdir(exist_ok=True)
    out = register.drop(columns=["as_of"]).copy()
    out.to_csv("reports/compliance_register.csv", index=False, date_format="%Y-%m-%d")
    write_html(grid, register, tables["types"], tables["buildings"], scores, as_of,
               Path("reports/compliance_matrix.html"))  # fmt: skip
    write_png(grid, tables["types"], tables["buildings"], scores, as_of,
              Path("reports/compliance_matrix.png"))  # fmt: skip
    print("\nSaved reports/compliance_register.csv, compliance_matrix.html and .png")


if __name__ == "__main__":
    main()
