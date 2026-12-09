"""PDF report (ReportLab). Evidence for every finding: document, page, values."""

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas import Finding, NotChecked

DISCLAIMER = "AI-assisted review; not a PPAP approval."
TYPE_LABELS = {
    "engineering_drawing": "Engineering drawing", "process_flow_diagram": "Process flow diagram",
    "pfmea": "PFMEA", "control_plan": "Control plan", "dimensional_inspection_report": "Dimensional inspection report",
    "material_test_report": "Material test report", "other": "Other",
}  # fmt: skip
PRIORITY_COLOR = {"High": colors.HexColor("#b42318"), "Medium": colors.HexColor("#b54708"),
                  "Low": colors.HexColor("#475467")}  # fmt: skip


def _p(text: object, style) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")), style)


def _table(rows: list[list], widths: list[float], header: bool = True) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d5dd")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]  # fmt: skip
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f2f4f7")))
    t.setStyle(TableStyle(style))
    return t


def build_report(
    meta: dict, documents: list[dict], findings: list[Finding], not_checked: list[NotChecked],
    status: str, synthetic: bool,
) -> bytes:  # fmt: skip
    """meta: supplier_name, part_number, project_reference, review_id. documents: filename, doc_type, ..."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title="PPAP Technical Validation Report")  # fmt: skip
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9.5)
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=17, alignment=0)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, spaceBefore=10)
    h3 = ParagraphStyle("h3", parent=ss["Heading4"], fontSize=9.5, spaceBefore=6, spaceAfter=2)
    story: list = [_p("PPAP Technical Validation Report", h1)]

    if synthetic:
        banner = Table([[_p("SYNTHETIC DATA: this review was run on synthetic test documents. Scores and "
                            "findings are not evidence about a real supplier.", body)]], colWidths=[180 * mm])  # fmt: skip
        banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef0c7")),
                                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#dc6803"))]))  # fmt: skip
        story += [banner, Spacer(1, 4)]
    story.append(_p(DISCLAIMER, body))
    story.append(Spacer(1, 6))

    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    head = [["Supplier", meta.get("supplier_name") or "(not entered)"],
            ["Part number", meta.get("part_number") or "(not entered)"],
            ["Project reference", meta.get("project_reference") or "(not entered)"],
            ["Report date", date], ["Review ID", meta.get("review_id", "")],
            ["Overall status", status]]  # fmt: skip
    story.append(_table([[_p(a, body), _p(b, body)] for a, b in head], [40 * mm, 140 * mm], header=False))

    story.append(_p("Document inventory and classification", h2))
    inv = [[_p(x, small) for x in ("File", "Classified as", "Confidence", "Status")]]
    for d in documents:
        status_txt = "OK" if d["status"] == "ok" else f"{d['status'].replace('_', ' ')}: manual review required"
        inv.append([_p(d["filename"], small), _p(TYPE_LABELS.get(d.get("doc_type") or "", "Not classified"), small),
                    _p(f"{d['classification_confidence']}%" if d.get("classification_confidence") is not None else "-", small),
                    _p(status_txt, small)])  # fmt: skip
    story.append(_table(inv, [60 * mm, 50 * mm, 22 * mm, 48 * mm]))

    story.append(_p("Summary", h2))
    by_cat = {c: sum(1 for f in findings if f.category == c) for c in ("completeness", "consistency", "dimensional", "fmea_cp")}
    by_pri = {p: sum(1 for f in findings if f.priority == p) for p in ("High", "Medium", "Low")}
    story.append(_p(f"{len(findings)} findings. By priority: High {by_pri['High']}, Medium {by_pri['Medium']}, "
                    f"Low {by_pri['Low']}. By category: completeness {by_cat['completeness']}, "
                    f"consistency {by_cat['consistency']}, dimensional {by_cat['dimensional']}, "
                    f"PFMEA vs Control Plan {by_cat['fmea_cp']}. Characteristics not checked: {len(not_checked)}.", body))  # fmt: skip

    story.append(_p("Findings", h2))
    if not findings:
        story.append(_p("No issues detected by the automated checks. Engineering judgement is still required.", body))
    else:
        rows = [[_p(x, small) for x in ("#", "Priority", "Category", "Finding")]]
        for i, f in enumerate(findings, start=1):
            rows.append([_p(i, small), _p(f.priority, small), _p(f.category, small), _p(f.title, small)])
        story.append(_table(rows, [8 * mm, 18 * mm, 24 * mm, 130 * mm]))

        story.append(_p("Evidence per finding", h2))
        for i, f in enumerate(findings, start=1):
            col = PRIORITY_COLOR.get(f.priority, colors.black)
            block: list = [Paragraph(f'<font color="{col.hexval().replace("0x", "#")}"><b>{i}. [{f.priority}]</b></font> '
                                     f"{escape(f.title)}", h3),
                           _p(f"Explanation: {f.explanation}", body), _p(f"Recommended action: {f.action}", body),
                           Spacer(1, 2)]  # fmt: skip
            ev_rows = [[_p(x, small) for x in ("Document", "Page", "Values")]]
            for e in f.evidence:
                vals = "; ".join(f"{k}: {v}" for k, v in e.values.items())
                if e.note:
                    vals = f"{e.note}. {vals}" if vals else e.note
                ev_rows.append([_p(e.document, small), _p(e.page if e.page is not None else "n/a", small), _p(vals, small)])
            block.append(_table(ev_rows, [55 * mm, 14 * mm, 111 * mm]))
            story.append(KeepTogether(block))

    story.append(_p("Characteristics not checked", h2))
    if not not_checked:
        story.append(_p("None.", body))
    else:
        story.append(_p("These were not verified by the tool and are not counted as passed.", body))
        rows = [[_p(x, small) for x in ("Characteristic", "Reason", "Document", "Page")]]
        for n in not_checked:
            rows.append([_p(f"{n.characteristic_id or ''} {n.name or ''}".strip(), small), _p(n.reason, small),
                         _p(n.document, small), _p(n.page if n.page is not None else "n/a", small)])  # fmt: skip
        story.append(_table(rows, [48 * mm, 70 * mm, 48 * mm, 14 * mm]))

    story += [Spacer(1, 10), _p(DISCLAIMER + " Engineers must review every finding and decide on PPAP status.", body)]
    doc.build(story)
    return buf.getvalue()
