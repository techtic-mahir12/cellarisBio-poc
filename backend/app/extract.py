"""Step 2: text and table extraction from PDF, XLSX, XLS, DOCX (and manually verified spec JSON).

Every format becomes the same thing: a list of pages, each with text and tables of string cells.
Spreadsheets treat each sheet as a "page" (1-based sheet number); DOCX has no fixed pages so
everything is page 1. A PDF with no extractable text is reported as such; there is no OCR here.
"""

import json
import logging
from pathlib import Path

from pydantic import BaseModel, Field

from app.config import load_yaml

logger = logging.getLogger(__name__)

Table = list[list[str]]


class Page(BaseModel):
    page: int
    label: str | None = None  # sheet name for spreadsheets
    text: str = ""
    tables: list[Table] = Field(default_factory=list)


class Extracted(BaseModel):
    filename: str
    file_type: str
    pages: list[Page] = Field(default_factory=list)
    status: str = "ok"  # ok | no_text_extracted | error
    message: str = ""
    json_spec: dict | None = None  # set for manually verified spec JSON

    @property
    def full_text(self) -> str:
        return "\n".join(p.text for p in self.pages)


def _cell(value: object) -> str:
    """Spreadsheet/DOCX cell -> clean string. 20.0 -> '20', 0.05 -> '0.05'. Never rounds."""
    if value is None:
        return ""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def _rows_to_text(rows: Table) -> str:
    return "\n".join(" | ".join(c for c in row).rstrip(" |") for row in rows if any(row))


def _clean_rows(rows: list[list[object]]) -> Table:
    cleaned = [[_cell(c) for c in row] for row in rows]
    return [r for r in cleaned if any(r)]


# --- PDF ---------------------------------------------------------------------------------------


def _pdf_tables(page) -> list[Table]:  # noqa: ANN001 (pdfplumber page)
    raw = page.extract_tables()
    tables = [t for t in raw if t and len(t) >= 2 and max(len(r) for r in t) >= 2]
    if tables:
        return [_clean_rows(t) for t in tables]
    # No ruling lines: rebuild the table from words first (keeps multi-word cells whole), then fall
    # back to pdfplumber's text-alignment detection.
    words_tables = _words_tables(page)
    if words_tables:
        return words_tables
    try:
        raw = page.extract_tables({"vertical_strategy": "text", "horizontal_strategy": "text"})
    except Exception:  # noqa: BLE001 - pdfplumber raises assorted errors on odd layouts
        return []
    out = []
    for t in raw:
        rows = _clean_rows(t)
        if len(rows) >= 3 and max(len(r) for r in rows) >= 3:
            out.append(rows)
    return out


def _words_tables(page) -> list[Table]:  # noqa: ANN001 (pdfplumber page)
    """Borderless table from word positions. Words closer than cell_gap_pt on a line form one cell.

    pdfplumber's text strategy can draw column edges through words ('Feature N' | 'ame') when
    left-aligned text above the table lines up with column starts. Column anchors are taken from the
    line with the most cells (normally the header row) and every cell goes to the last anchor at or left
    of its start.
    """
    cfg = load_yaml("header_map")["pdf_borderless"]
    words = sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"]))
    lines: list[list[dict]] = []
    for w in words:
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= cfg["line_tolerance_pt"]:
            lines[-1].append(w)
        else:
            lines.append([w])
    seg_lines: list[list[tuple[float, str]]] = []
    for line in lines:
        line.sort(key=lambda w: w["x0"])
        segs: list[list] = [[line[0]["x0"], line[0]["x1"], line[0]["text"]]]
        for w in line[1:]:
            if w["x0"] - segs[-1][1] > cfg["cell_gap_pt"]:
                segs.append([w["x0"], w["x1"], w["text"]])
            else:
                segs[-1][1], segs[-1][2] = w["x1"], f"{segs[-1][2]} {w['text']}"
        seg_lines.append([(s[0], s[2]) for s in segs])
    tol = cfg["anchor_tolerance_pt"]
    runs: list[list[list[tuple[float, str]]]] = []
    open_run = False
    for segs in seg_lines:  # consecutive lines with enough cells form one table
        if len(segs) >= cfg["min_columns"]:
            if open_run:
                runs[-1].append(segs)
            else:
                runs.append([segs])
            open_run = True
        elif open_run and _continues(runs[-1][-1], segs, tol):
            runs[-1][-1] = _merge_wrapped(runs[-1][-1], segs, tol)  # wrapped cell ("Characteristic / Name")
        else:
            open_run = False
    out: list[Table] = []
    for run in runs:
        rows = run
        if len(rows) < cfg["min_rows"]:
            continue
        anchors = [x for x, _ in max(rows, key=len)]
        table: Table = []
        for segs in rows:
            cells = [""] * len(anchors)
            for x0, text in segs:
                col = max((i for i, a in enumerate(anchors) if a <= x0 + tol), default=0)
                cells[col] = f"{cells[col]} {text}".strip()
            table.append(cells)
        out.append(table)
    return out


def _continues(prev: list[tuple[float, str]], segs: list[tuple[float, str]], tol: float) -> bool:
    """A short line whose every cell starts where a cell of the row above starts is wrapped text."""
    return all(any(abs(x0 - px) <= tol for px, _ in prev) for x0, _ in segs)


Segs = list[tuple[float, str]]


def _merge_wrapped(prev: Segs, segs: Segs, tol: float) -> Segs:
    out = list(prev)
    for x0, text in segs:
        i = next(i for i, (px, _) in enumerate(out) if abs(x0 - px) <= tol)
        out[i] = (out[i][0], f"{out[i][1]} {text}")
    return out


def _extract_pdf(path: Path) -> Extracted:
    import pdfplumber
    import pymupdf

    pages: list[Page] = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            pages.append(Page(page=i, text=page.extract_text() or "", tables=_pdf_tables(page)))
    min_chars = load_yaml("classification")["min_text_chars"]
    total = sum(len(p.text.strip()) for p in pages)
    ex = Extracted(filename=path.name, file_type="pdf", pages=pages)
    if total < min_chars:
        with pymupdf.open(path) as doc:
            has_images = any(pg.get_images() for pg in doc)
        ex.status = "no_text_extracted"
        ex.message = (
            "No text extracted - manual review required"
            + (" (page images only; scanned document, OCR is out of scope)" if has_images else "")
        )
    return ex


# --- spreadsheets ------------------------------------------------------------------------------


def _extract_xlsx(path: Path) -> Extracted:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    pages = []
    for i, ws in enumerate(wb.worksheets, start=1):
        rows = _clean_rows([list(r) for r in ws.iter_rows(values_only=True)])
        pages.append(Page(page=i, label=ws.title, text=_rows_to_text(rows), tables=[rows] if rows else []))
    wb.close()
    return _spreadsheet_result(path, "xlsx", pages)


def _extract_xls(path: Path) -> Extracted:
    import xlrd

    wb = xlrd.open_workbook(path)
    pages = []
    for i, sh in enumerate(wb.sheets(), start=1):
        rows = _clean_rows([sh.row_values(r) for r in range(sh.nrows)])
        pages.append(Page(page=i, label=sh.name, text=_rows_to_text(rows), tables=[rows] if rows else []))
    return _spreadsheet_result(path, "xls", pages)


def _spreadsheet_result(path: Path, file_type: str, pages: list[Page]) -> Extracted:
    ex = Extracted(filename=path.name, file_type=file_type, pages=pages)
    if not any(p.text.strip() for p in pages):
        ex.status = "no_text_extracted"
        ex.message = "Spreadsheet has no readable cells - manual review required"
    return ex


# --- DOCX --------------------------------------------------------------------------------------


def _extract_docx(path: Path) -> Extracted:
    import docx

    doc = docx.Document(path)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    tables = [_clean_rows([[c.text for c in row.cells] for row in t.rows]) for t in doc.tables]
    tables = [t for t in tables if t]
    text = "\n".join(paragraphs + [_rows_to_text(t) for t in tables])
    ex = Extracted(
        filename=path.name,
        file_type="docx",
        pages=[Page(page=1, text=text, tables=tables)],
        message="DOCX has no fixed pages; all content is reported as page 1",
    )
    if not text.strip():
        ex.status = "no_text_extracted"
        ex.message = "DOCX has no readable text - manual review required"
    return ex


# --- manually verified spec JSON ----------------------------------------------------------------


def _extract_json(path: Path) -> Extracted:
    data = json.loads(path.read_text(encoding="utf-8"))
    ex = Extracted(
        filename=path.name,
        file_type="json",
        pages=[Page(page=1, text=json.dumps(data, indent=1))],
        json_spec=data if isinstance(data, dict) else None,
    )
    return ex


_HANDLERS = {
    ".pdf": _extract_pdf,
    ".xlsx": _extract_xlsx,
    ".xls": _extract_xls,
    ".docx": _extract_docx,
    ".json": _extract_json,
}


def extract_file(path: Path) -> Extracted:
    """Extract text and tables from one file. Never raises: failures come back as status 'error'."""
    path = Path(path)
    ext = path.suffix.lower()
    base = {"filename": path.name, "file_type": ext.lstrip("."), "status": "error"}
    handler = _HANDLERS.get(ext)
    if handler is None:
        return Extracted(**base, message=f"Unsupported file type {ext}")
    try:
        return handler(path)
    except Exception as exc:  # noqa: BLE001 - corrupt/encrypted files must not crash the review
        logger.warning("Extraction failed for %s: %s", path.name, exc)
        return Extracted(**base, message=f"Could not read file: {exc}")
