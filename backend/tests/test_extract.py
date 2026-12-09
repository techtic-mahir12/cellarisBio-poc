import json
from decimal import Decimal

from ppapgen.render import scanned_copy, write_doc  # scripts/ added to sys.path by conftest

from app.extract import extract_file
from app.pipeline import process_file

META = [("Part Number", "ABC-100"), ("Revision", "B")]
HEADER = ["Char ID", "Description", "Nominal"]
ROWS = [["C01", "Diameter", Decimal("20.00")], ["C02", "Length", Decimal("55.5")]]


def _table_cells(ex):
    return [c for p in ex.pages for t in p.tables for row in t for c in row]


def test_pdf_text_tables_and_pages(make_doc):
    path = make_doc("a.pdf", "Engineering Drawing", META, HEADER, ROWS, break_before_table=True)
    ex = extract_file(path)
    assert ex.status == "ok" and ex.file_type == "pdf"
    assert "Part Number: ABC-100" in ex.pages[0].text
    table_page = next(p for p in ex.pages if p.tables)
    assert table_page.page == 2  # page numbers are real, so findings can cite them
    assert ["C01", "Diameter", "20.00"] in table_page.tables[0]  # PDF text keeps trailing zeros


def test_xlsx(make_doc):
    ex = extract_file(make_doc("a.xlsx", "Inspection", META, HEADER, ROWS))
    assert ex.status == "ok" and ex.file_type == "xlsx"
    assert ex.pages[0].label == "Data" and ex.pages[0].page == 1
    assert "Part Number | ABC-100" in ex.pages[0].text
    assert ["C01", "Diameter", "20"] in ex.pages[0].tables[0]  # 20.0 float is written as 20, never 20.0000001


def test_xls(make_doc):
    ex = extract_file(make_doc("a.xls", "Inspection", META, HEADER, ROWS))
    assert ex.status == "ok" and ex.file_type == "xls"
    assert ["C02", "Length", "55.5"] in ex.pages[0].tables[0]


def test_docx(make_doc):
    ex = extract_file(make_doc("a.docx", "Packaging Spec", META, HEADER, ROWS))
    assert ex.status == "ok" and ex.file_type == "docx"
    assert "Part Number: ABC-100" in ex.pages[0].text
    assert ["C01", "Diameter", "20.00"] in ex.pages[0].tables[0]


def test_json_spec(tmp_path):
    p = tmp_path / "spec.json"
    p.write_text(json.dumps({"part_number": "ABC-100", "characteristics": []}))
    ex = extract_file(p)
    assert ex.json_spec["part_number"] == "ABC-100"


def test_scanned_pdf_is_reported_not_guessed(make_doc, tmp_path):
    src = make_doc("text.pdf", "Material Test Report", META, ["Property", "Value"], [["Carbon", "0.45"]])
    scan = tmp_path / "scan.pdf"
    scanned_copy(src, scan)
    ex = extract_file(scan)
    assert ex.status == "no_text_extracted"
    assert "manual review" in ex.message.lower()
    # Through the pipeline: explicit status, no document type (never silently "Other").
    result = process_file(scan, use_llm=False)
    assert result.status == "no_text_extracted"
    assert result.doc_type is None and result.classification.method == "none"
    assert "manual review" in result.status_message.lower()


def test_corrupt_and_unsupported_files_do_not_crash(tmp_path):
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a spreadsheet")
    assert extract_file(bad).status == "error"
    exe = tmp_path / "x.exe"
    exe.write_bytes(b"MZ")
    ex = extract_file(exe)
    assert ex.status == "error" and "Unsupported" in ex.message
    assert process_file(bad, use_llm=False).status == "error"


def test_borderless_pdf_table_is_still_found(make_doc):
    rows = [[f"C{i:02d}", f"Feature {i}", Decimal(i) + Decimal("0.5")] for i in range(1, 6)]
    path = make_doc("b.pdf", "Report", META, HEADER, rows, grid=False)
    ex = extract_file(path)
    assert any(len(t) >= 4 for p in ex.pages for t in p.tables)


def test_write_doc_rejects_unknown_format(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        write_doc(tmp_path / "x.zip", "zip", "t", [], [], [])
