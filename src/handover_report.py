"""Step 3 and 5: check a handover model against the IDS and write the pass/fail report.

Run with:  uv run python src/handover_report.py                          (checks campus_handover.ifc)
           uv run python src/handover_report.py data/raw/ifc/campus.ifc  (any IFC file)
           uv run python src/handover_report.py --strict                 (exit code 1 if it fails, for CI)

Creates, in reports/handover/<model name>/:
  handover_report.html   our own report: verdict, asset-by-requirement grid, what to fix
  handover_report.pdf    the same, to attach to the acceptance certificate
  ifctester_report.html  ifctester's own standard report (good for checking our reading of it)
  handover_issues.bcf    one BCF issue per failing asset: open it in Bonsai to jump to the object
  handover_results.csv   every single check, one row each
"""

import argparse
import html
from datetime import datetime
from pathlib import Path

import ifcopenshell
import pandas as pd
from ifctester import reporter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import handover

GREEN, RED, GREY = "#1a7f37", "#c62828", "#6e7781"
PASS_BG, FAIL_BG = "#dafbe1", "#ffebe9"


def asset_grid(results):
    """Rows = assets, columns = requirements, cells = pass / fail / '' (not required)."""
    assets = results[results["spec_id"] != "SPACE"]
    grid = assets.pivot_table(
        index=["spec_id", "asset"], columns="req_id", values="status", aggfunc="first"
    ).fillna("")
    order = pd.read_csv(handover.ASSET_TYPES_CSV)["asset_type"].tolist()
    grid = grid.reset_index()
    grid["order"] = grid["spec_id"].map({code: i for i, code in enumerate(order)})
    return grid.sort_values(["order", "asset"]).drop(columns="order").set_index("asset")


def fix_hint(row, requirements):
    """Tell the person exactly where in Bonsai the missing value lives."""
    req = requirements.loc[row.req_id]
    if isinstance(req.property_set, str):
        where = f"property set {req.property_set} > {req.property}"
    else:
        where = f"attribute {req.property}"
    rule = req.plain_english
    return f"{where} ({rule[0].lower()}{rule[1:]})"


def write_html(path, model_name, summary, results, specs, requirements):
    grid = asset_grid(results)
    req_ids = [c for c in grid.columns if c.startswith("R")]
    failures = results[results["status"] == "fail"].sort_values(["asset", "req_id"])
    colour = GREEN if summary["verdict"] == "PASS" else RED

    def cell(value):
        if value == "pass":
            return f'<td style="background:{PASS_BG};color:{GREEN}">✔ pass</td>'
        if value == "fail":
            return f'<td style="background:{FAIL_BG};color:{RED};font-weight:600">✘ fail</td>'
        return f'<td style="color:{GREY}">n/a</td>'

    header = "".join(
        f'<th title="{html.escape(requirements.loc[r].plain_english)}">{r}<br>'
        f"<small>{requirements.loc[r].property}</small></th>"
        for r in req_ids
    )
    grid_rows = "".join(
        f"<tr><th>{asset}</th>" + "".join(cell(row[r]) for r in req_ids) + "</tr>"
        for asset, row in grid.iterrows()
    )
    fail_rows = (
        "".join(
            f"<tr><td>{html.escape(r.asset)}</td><td>{r.req_id}</td><td>{html.escape(r.requirement)}</td>"
            f"<td>{html.escape(r.reason)}</td><td>{html.escape(fix_hint(r, requirements))}</td></tr>"
            for r in failures.itertuples()
        )
        or '<tr><td colspan="5">Nothing to fix.</td></tr>'
    )
    spec_rows = "".join(
        f"<tr><td>{s.spec}</td><td>{s.found}</td><td>{s.found - s.failed}</td>"
        + cell(s.status)
        + f"<td>{html.escape(s.problem)}</td></tr>"
        for s in specs.itertuples()
    )
    missing = (
        f"<p style='color:{RED}'><b>Not in the model at all:</b> {', '.join(summary['missing_asset_types'])}</p>"
        if summary["missing_asset_types"]
        else ""
    )
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Handover report: {html.escape(model_name)}</title>
<style>
 body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1f2328; max-width: 1100px; }}
 table {{ border-collapse: collapse; margin: 0.5rem 0 1.5rem; font-size: 0.9rem; }}
 th, td {{ border: 1px solid #d0d7de; padding: 4px 8px; text-align: left; }}
 thead th {{ background: #f6f8fa; }}
 .verdict {{ font-size: 2rem; font-weight: 700; color: white; background: {colour};
            display: inline-block; padding: 0.3rem 1.2rem; border-radius: 6px; }}
 .stats span {{ display: inline-block; margin-right: 2rem; }}
</style></head><body>
<h1>BIM-to-FM handover report</h1>
<p>Model: <b>{html.escape(model_name)}</b> &nbsp;·&nbsp; Requirements: <b>{handover.IDS_PATH.name}</b>
 (buildingSMART IDS 1.0) &nbsp;·&nbsp; Checked: {datetime.now():%d %b %Y %H:%M}</p>
<p class="verdict">{summary["verdict"]}</p>
<p class="stats">
 <span><b>{summary["assets_passed"]} of {summary["assets_total"]}</b> assets complete</span>
 <span><b>{summary["specifications_passed"]} of {summary["specifications_total"]}</b> asset types pass</span>
 <span><b>{summary["checks_passed"]} of {summary["checks_total"]}</b> single checks pass</span>
</p>
{missing}
<h2>What to fix ({len(failures)})</h2>
<table><thead><tr><th>Asset</th><th>Rule</th><th>Property</th><th>Problem</th><th>Where to fix it</th></tr></thead>
<tbody>{fail_rows}</tbody></table>
<h2>Asset by requirement</h2>
<table><thead><tr><th>Asset</th>{header}</tr></thead><tbody>{grid_rows}</tbody></table>
<h2>By asset type</h2>
<table><thead><tr><th>Asset type</th><th>In model</th><th>Complete</th><th>Status</th><th>Note</th></tr></thead>
<tbody>{spec_rows}</tbody></table>
<p style="color:{GREY}">Acceptance rule: the handover PASSES only when every asset type is present
and every asset meets every requirement. Hover a column header to read the rule in plain English.</p>
</body></html>"""
    path.write_text(page, encoding="utf-8")


def write_pdf(path, model_name, summary, results, requirements):
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(
        str(path), pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm
    )
    colour = GREEN if summary["verdict"] == "PASS" else RED
    story = [
        Paragraph("BIM-to-FM handover report", styles["Title"]),
        Paragraph(
            f"Model: <b>{html.escape(model_name)}</b> · Requirements: {handover.IDS_PATH.name} (IDS 1.0) · "
            f"Checked {datetime.now():%d %b %Y %H:%M}",
            styles["Normal"],
        ),
        Spacer(1, 4 * mm),
        Paragraph(
            f'<font color="{colour}" size="20"><b>{summary["verdict"]}</b></font>',
            styles["Normal"],
        ),
        Spacer(1, 6 * mm),
        Paragraph(
            f"{summary['assets_passed']} of {summary['assets_total']} assets complete · "
            f"{summary['specifications_passed']} of {summary['specifications_total']} asset types pass · "
            f"{summary['checks_passed']} of {summary['checks_total']} checks pass",
            styles["Normal"],
        ),
        Spacer(1, 4 * mm),
    ]
    if summary["missing_asset_types"]:
        story.append(
            Paragraph(
                f"<b>Not in the model at all:</b> {', '.join(summary['missing_asset_types'])}",
                styles["Normal"],
            )
        )

    # The asset grid
    grid = asset_grid(results)
    req_ids = [c for c in grid.columns if c.startswith("R")]
    symbol = {"pass": "pass", "fail": "FAIL", "": "-"}
    data = [["Asset"] + [f"{r}\n{requirements.loc[r].property}" for r in req_ids]]
    data += [
        [asset] + [symbol[row[r]] for r in req_ids] for asset, row in grid.iterrows()
    ]
    table = Table(data, repeatRows=1)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d7de")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f6f8fa")),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
    ]
    for y, row in enumerate(data[1:], start=1):
        for x, value in enumerate(row[1:], start=1):
            if value in ("pass", "FAIL"):
                bg = PASS_BG if value == "pass" else FAIL_BG
                style.append(("BACKGROUND", (x, y), (x, y), colors.HexColor(bg)))
    table.setStyle(TableStyle(style))
    story += [
        Spacer(1, 4 * mm),
        Paragraph("Asset by requirement", styles["Heading2"]),
        table,
    ]

    # What to fix
    failures = results[results["status"] == "fail"].sort_values(["asset", "req_id"])
    if len(failures):
        fix = [["Asset", "Rule", "Property", "Problem"]] + [
            [r.asset, r.req_id, r.requirement, r.reason] for r in failures.itertuples()
        ]
        fix_table = Table(fix, repeatRows=1)
        fix_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d7de")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f6f8fa")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story += [
            Paragraph(f"What to fix ({len(failures)})", styles["Heading2"]),
            fix_table,
        ]
    doc.build(story)


def run(ifc_path, out_dir=None):
    """Check one model and write every report. Returns (summary, results, specs)."""
    ifc_path = Path(ifc_path)
    out_dir = Path(out_dir or Path("reports/handover") / ifc_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)
    requirements = pd.read_csv(handover.REQUIREMENTS_CSV).set_index("req_id")

    model = ifcopenshell.open(
        str(ifc_path)
    )  # keep it open: the ifctester reports below read it
    id_doc, results, specs = handover.validate(model)
    summary = handover.summarise(results, specs)

    results.to_csv(out_dir / "handover_results.csv", index=False)
    write_html(
        out_dir / "handover_report.html",
        ifc_path.name,
        summary,
        results,
        specs,
        requirements,
    )
    write_pdf(
        out_dir / "handover_report.pdf", ifc_path.name, summary, results, requirements
    )

    standard = reporter.Html(id_doc)  # ifctester's own report
    standard.report()
    standard.to_file(str(out_dir / "ifctester_report.html"))
    bcf = reporter.Bcf(id_doc)  # issues Bonsai (and most BIM tools) can open
    bcf.report()
    bcf.to_file(str(out_dir / "handover_issues.bcf"))
    return summary, results, specs, out_dir


def main():
    parser = argparse.ArgumentParser(
        description="Check a handover model against the IDS."
    )
    parser.add_argument("ifc", nargs="?", default="data/raw/ifc/campus_handover.ifc")
    parser.add_argument(
        "--out", help="folder for the reports (default reports/handover/<model>)"
    )
    parser.add_argument(
        "--strict", action="store_true", help="exit with code 1 if the handover fails"
    )
    args = parser.parse_args()

    summary, results, _, out_dir = run(args.ifc, args.out)
    print(f"\nHANDOVER {summary['verdict']}: {args.ifc}")
    print(
        f"  {summary['assets_passed']}/{summary['assets_total']} assets complete, "
        f"{summary['specifications_passed']}/{summary['specifications_total']} asset types pass, "
        f"{summary['checks_passed']}/{summary['checks_total']} checks pass"
    )
    if summary["missing_asset_types"]:
        print(f"  Not in the model at all: {', '.join(summary['missing_asset_types'])}")
    failures = results[results["status"] == "fail"]
    if len(failures):
        print(f"\nWhat to fix ({len(failures)}):")
        shown = failures.sort_values(["asset", "req_id"]).head(25)
        print(
            shown[["asset", "req_id", "requirement", "reason"]].to_string(index=False)
        )
        if len(failures) > 25:
            print(f"  ... and {len(failures) - 25} more (see the report)")
    print(f"\nReports in {out_dir}/ (open handover_report.html in your browser)")
    if args.strict and summary["verdict"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
