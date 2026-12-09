"""File writers: every document is 'title + header lines + one table' in PDF, XLSX, XLS or DOCX."""

from decimal import Decimal
from pathlib import Path

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

Row = list  # cells are str | Decimal | int


def _num(v):
    """Spreadsheet cell: Decimal -> float so the sheet holds a real number; text stays text."""
    return float(v) if isinstance(v, Decimal) else v


def write_doc(
    path: Path,
    fmt: str,
    title: str,
    meta: list[tuple[str, str]],
    header: list[str],
    rows: list[Row],
    *,
    meta_layout: str = "stacked",
    top_blank: int = 0,
    grid: bool = True,
    break_before_table: bool = False,
    lines: list[str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "pdf":
        _pdf(path, title, meta, header, rows, grid, break_before_table, lines)
    elif fmt == "xlsx":
        _xlsx(path, title, meta, header, rows, meta_layout, top_blank)
    elif fmt == "xls":
        _xls(path, title, meta, header, rows, meta_layout, top_blank)
    elif fmt == "docx":
        _docx(path, title, meta, header, rows)
    else:
        raise ValueError(fmt)


def _sheet_rows(title, meta, header, rows, meta_layout, top_blank) -> list[Row]:
    """The grid of cells for a spreadsheet: title, meta block, blank rows, header, data."""
    out: list[Row] = [[title], []]
    if meta_layout == "inline":
        for i in range(0, len(meta), 2):
            out.append([x for pair in meta[i : i + 2] for x in pair])
    else:
        out.extend([[k, v] for k, v in meta])
    out.extend([] for _ in range(top_blank))
    out.append(list(header))
    out.extend(rows)
    return out


def _xlsx(path, title, meta, header, rows, meta_layout, top_blank) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    for r in _sheet_rows(title, meta, header, rows, meta_layout, top_blank):
        ws.append([_num(c) for c in r])
    wb.save(path)


def _xls(path, title, meta, header, rows, meta_layout, top_blank) -> None:
    import xlwt

    wb = xlwt.Workbook()
    ws = wb.add_sheet("Data")
    for i, r in enumerate(_sheet_rows(title, meta, header, rows, meta_layout, top_blank)):
        for j, c in enumerate(r):
            ws.write(i, j, _num(c))
    wb.save(str(path))


def _docx(path, title, meta, header, rows) -> None:
    import docx

    d = docx.Document()
    d.add_heading(title, level=1)
    for k, v in meta:
        d.add_paragraph(f"{k}: {v}")
    t = d.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for i, h in enumerate(header):
        t.rows[0].cells[i].text = h
    for r in rows:
        cells = t.add_row().cells
        for i, c in enumerate(r):
            cells[i].text = str(c)
    d.save(path)


def _pdf(path, title, meta, header, rows, grid, break_before_table, lines) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", FONT))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", FONT_BOLD))
    h1 = ParagraphStyle("h1", fontName="DejaVu-Bold", fontSize=15, spaceAfter=8)
    body = ParagraphStyle("b", fontName="DejaVu", fontSize=9.5, leading=13)
    cell = ParagraphStyle("c", fontName="DejaVu", fontSize=7.5, leading=9)
    head = ParagraphStyle("hc", fontName="DejaVu-Bold", fontSize=7.5, leading=9)

    def esc(s) -> str:
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    story = [Paragraph(esc(title), h1)]
    story += [Paragraph(f"{esc(k)}: {esc(v)}", body) for k, v in meta]
    for ln in lines or []:
        story.append(Paragraph(esc(ln), body))
    story.append(Spacer(1, 8))
    if header:
        if break_before_table:
            story.append(PageBreak())
        data = [[Paragraph(esc(h), head) for h in header]]
        data += [[Paragraph(esc(c), cell) for c in r] for r in rows]
        t = Table(data, repeatRows=1)
        shade = colors.HexColor("#e6e6e6")
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), shade)]
        if grid:
            style.append(("GRID", (0, 0), (-1, -1), 0.5, colors.black))
        t.setStyle(TableStyle(style))
        story.append(t)
    SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=28,
                      bottomMargin=28).build(story)  # fmt: skip


def scanned_copy(src_pdf: Path, dest_pdf: Path) -> None:
    """Rasterise a PDF into an image-only PDF (no text layer), like a scan."""
    import pymupdf

    with pymupdf.open(src_pdf) as doc, pymupdf.open() as out:
        for page in doc:
            pix = page.get_pixmap(dpi=90, colorspace=pymupdf.csGRAY)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, pixmap=pix)
        out.save(dest_pdf)
