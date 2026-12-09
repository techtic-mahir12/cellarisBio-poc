from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

META = [("Part Number", "ABC-100"), ("Revision", "B")]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    with TestClient(app) as c:
        yield c


def _files(make_doc):
    drawing = make_doc("Drawing.pdf", "Engineering Drawing", META, ["Char ID", "Dimension", "Nominal", "Upper Tol", "Lower Tol", "Unit"],
                       [["C01", "Dia", "20.00", "+0.05", "-0.05", "mm"]])  # fmt: skip
    insp = make_doc("Inspection.xlsx", "Dimensional Inspection Report", META, ["Char ID", "Description", "Unit", "S1", "S2"],
                    [["C01", "Dia", "mm", Decimal("20.01"), Decimal("20.02")]])  # fmt: skip
    packaging = make_doc("Packaging.docx", "Packaging Specification", META, ["Item", "Requirement"], [["Container", "Tote"]])
    return [drawing, insp, packaging]


def _upload(client, paths, **form):
    files = [("files", (p.name, p.read_bytes(), "application/octet-stream")) for p in paths]
    return client.post("/api/reviews", files=files, data=form)


def test_upload_multiple_documents_and_read_status(client, make_doc):
    r = _upload(client, _files(make_doc), supplier_name="Acme", part_number="ABC-100", project_reference="P-1")
    assert r.status_code == 201
    rid = r.json()["id"]
    body = client.get(f"/api/reviews/{rid}").json()  # background task has run by now
    assert body["status"] == "done" and body["supplier_name"] == "Acme" and body["llm_used"] is False
    docs = {d["filename"]: d for d in body["documents"]}
    assert docs["Drawing.pdf"]["doc_type"] == "engineering_drawing"
    assert docs["Inspection.xlsx"]["doc_type"] == "dimensional_inspection_report"
    assert docs["Packaging.docx"]["doc_type"] == "other"
    assert docs["Drawing.pdf"]["part_number"] == "ABC-100" and docs["Drawing.pdf"]["revision"] == "B"
    assert all(d["status"] == "ok" for d in docs.values())
    s = body["summary"]
    assert s["documents_total"] == 3 and s["documents_processed"] == 3
    assert "pfmea" in s["missing_required"] and "engineering_drawing" not in s["missing_required"]  # completeness
    # Full structured JSON with provenance for one document
    full = client.get(f"/api/reviews/{rid}/documents/{docs['Inspection.xlsx']['id']}").json()
    sample = full["inspection_results"][0]["samples"][0]
    assert sample["value"] == "20.01" and sample["source_page"] == 1
    assert full["inspection_results"][0]["source_document"] == "Inspection.xlsx"


def test_scanned_document_is_flagged_in_review(client, make_doc, tmp_path):
    from ppapgen.render import scanned_copy

    text_pdf = make_doc("mtr_src.pdf", "Material Test Report", META, ["Property", "Value"], [["Carbon", "0.45"]])
    scan = tmp_path / "Cert.pdf"
    scanned_copy(text_pdf, scan)
    rid = _upload(client, [scan]).json()["id"]
    body = client.get(f"/api/reviews/{rid}").json()
    d = body["documents"][0]
    assert d["status"] == "no_text_extracted" and d["doc_type"] is None and "manual review" in d["status_message"].lower()
    assert body["summary"]["needs_manual_review"] == ["Cert.pdf"]


def test_rejects_unsupported_type_and_empty_upload(client, tmp_path):
    exe = tmp_path / "evil.exe"
    exe.write_bytes(b"MZ")
    assert _upload(client, [exe]).status_code == 400
    assert client.post("/api/reviews", data={"supplier_name": "x"}).status_code == 422  # no files at all


def test_rejects_oversize_file(client, make_doc, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    assert _upload(client, _files(make_doc)[:1]).status_code == 413


def test_path_traversal_filename_is_neutralised(client, make_doc):
    p = _files(make_doc)[0]
    r = client.post("/api/reviews", files=[("files", ("../../etc/passwd.pdf", p.read_bytes(), "application/pdf"))])
    assert r.status_code == 201
    assert r.json()["documents"][0]["filename"] == "passwd.pdf"
    assert not any(settings.upload_dir.rglob("passwd.pdf")) or all(
        settings.upload_dir in f.parents for f in settings.upload_dir.rglob("*passwd.pdf")
    )


def test_unknown_review_and_document_404(client):
    assert client.get("/api/reviews/99999").status_code == 404
    assert client.get("/api/reviews/99999/documents/1").status_code == 404


def test_findings_and_report_endpoints(client, make_doc):
    """Findings carry document + page evidence; the report is a real PDF with the disclaimer."""
    drawing = make_doc("Drawing.pdf", "Engineering Drawing", META, ["Char ID", "Dimension", "Nominal", "Upper Tol", "Lower Tol", "Unit"],
                       [["C01", "Dia", "20.00", "+0.05", "-0.05", "mm"]])  # fmt: skip
    insp = make_doc("Inspection.xlsx", "Dimensional Inspection Report", [("Part Number", "ABC-100"), ("Revision", "A")],
                    ["Char ID", "Description", "Unit", "S1", "S2"], [["C01", "Dia", "mm", Decimal("20.01"), Decimal("20.08")]])  # fmt: skip
    rid = _upload(client, [drawing, insp], supplier_name="Acme", part_number="ABC-100", synthetic="true").json()["id"]
    body = client.get(f"/api/reviews/{rid}/findings").json()
    assert body["status"] == "done" and body["synthetic"] is True
    assert body["overall_status"] == "Engineering review required"
    types = {f["type"] for f in body["findings"]}
    assert {"out_of_tolerance", "revision_mismatch", "missing_document"} <= types
    oot = next(f for f in body["findings"] if f["type"] == "out_of_tolerance")
    assert oot["priority"] == "High" and "0.03" in oot["explanation"]
    assert all(e["document"] for e in oot["evidence"]) and {e["page"] for e in oot["evidence"]} == {1}
    assert "approved" not in str(body).lower().replace("not a ppap approval", "")
    pdf = client.get(f"/api/reviews/{rid}/report.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF") and len(pdf.content) > 2000


def test_manual_spec_json_upload_is_used_as_the_drawing(client, make_doc, tmp_path):
    """Doc §3 M3: a manually verified specification (.json) can stand in for a scanned/CAD drawing."""
    import json

    spec = tmp_path / "Drawing_spec.json"
    spec.write_text(json.dumps({"part_number": "ABC-100", "revision": "B", "characteristics": [
        {"characteristic_id": "C01", "name": "Dia", "nominal": "20.00", "upper_tol": "0.05", "lower_tol": "-0.05",
         "unit": "mm"}]}))  # fmt: skip
    insp = make_doc("Inspection.xlsx", "Dimensional Inspection Report", META, ["Char ID", "Description", "Unit", "S1"],
                    [["C01", "Dia", "mm", Decimal("20.08")]])  # fmt: skip
    r = _upload(client, [spec, insp], part_number="ABC-100")
    assert r.status_code == 201
    rid = r.json()["id"]
    docs = {d["filename"]: d for d in client.get(f"/api/reviews/{rid}").json()["documents"]}
    assert docs["Drawing_spec.json"]["doc_type"] == "engineering_drawing"
    oot = next(f for f in client.get(f"/api/reviews/{rid}/findings").json()["findings"] if f["type"] == "out_of_tolerance")
    assert "Drawing_spec.json" in {e["document"] for e in oot["evidence"]}


def test_uploaded_files_are_deleted_after_review_but_report_still_works(client, make_doc):
    """Doc §5 temporary storage: originals are removed once processed; results live in the database."""
    rid = _upload(client, _files(make_doc), part_number="ABC-100").json()["id"]
    assert client.get(f"/api/reviews/{rid}").json()["status"] == "done"
    assert not (settings.upload_dir / str(rid)).exists()
    assert client.get(f"/api/reviews/{rid}/report.pdf").content.startswith(b"%PDF")


def test_uploads_kept_when_cleanup_is_switched_off(client, make_doc, monkeypatch):
    monkeypatch.setattr(settings, "delete_uploads_after_review", False)
    rid = _upload(client, _files(make_doc), part_number="ABC-100").json()["id"]
    assert len(list((settings.upload_dir / str(rid)).iterdir())) == 3


def test_test_data_download(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "test_data_zip", tmp_path / "missing.zip")
    assert client.get("/api/test-data.zip").status_code == 404
    z = tmp_path / "t.zip"
    z.write_bytes(b"PK\x05\x06" + b"\x00" * 18)  # empty zip
    monkeypatch.setattr(settings, "test_data_zip", z)
    r = client.get("/api/test-data.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "ppap_test_data.zip" in r.headers["content-disposition"]


def test_findings_unknown_review_is_404(client):
    assert client.get("/api/reviews/9999/findings").status_code == 404
    assert client.get("/api/reviews/9999/report.pdf").status_code == 404
