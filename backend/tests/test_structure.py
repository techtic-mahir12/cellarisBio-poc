from decimal import Decimal

from app import llm
from app.pipeline import process_file

D = Decimal
META = [("Part Number", "ABC-100"), ("Revision", "Rev. B"), ("Material", "AISI 1045"), ("Supplier", "Acme")]


def run(path, use_llm=False):
    return process_file(path, use_llm)


def by_id(chars):
    return {c.characteristic_id_norm: c for c in chars}


# --- drawing -----------------------------------------------------------------------------------


def test_drawing_split_columns_all_tolerance_styles(make_doc):
    header = ["Char ID", "Dimension", "Nominal", "Upper Tol", "Lower Tol", "Lower Limit", "Upper Limit", "Unit",
              "Special Char", "Notes"]  # fmt: skip
    rows = [
        ["C01", "Diameter", "20.00", "+0.05", "-0.05", "", "", "mm", "◆", ""],
        ["C02", "Cross hole", "", "", "", "19.95", "20.05", "mm", "", ""],
        ["C03", "Roughness", "", "", "", "", "1.60", "um", "", ""],
        ["C04", "Wall", "", "", "", "2.50", "", "mm", "", ""],
        ["C05", "Pitch", "50.00", "", "", "", "", "mm", "", "BASIC"],
        ["C06", "Shoulder", "35.0", "", "", "", "", "mm", "", "REF"],
        ["C07", "Position", "", "", "", "", "", "mm", "SC", "POS ⌀ 0.10 A B"],
        ["C08", "Plain nominal", "10.00", "", "", "", "", "mm", "", ""],
    ]
    r = run(make_doc("d.pdf", "Engineering Drawing", META, header, rows, break_before_table=True))
    c = by_id(r.drawing_characteristics)
    assert (c["C01"].kind, c["C01"].nominal, c["C01"].upper_tol, c["C01"].lower_tol) == ("bilateral", D("20.00"), D("0.05"), D("-0.05"))
    assert (c["C02"].kind, c["C02"].lower_limit, c["C02"].upper_limit) == ("limits", D("19.95"), D("20.05"))
    assert (c["C03"].kind, c["C03"].upper_limit, c["C03"].lower_limit, c["C03"].unit) == ("max", D("1.60"), None, "um")
    assert (c["C04"].kind, c["C04"].lower_limit, c["C04"].upper_limit) == ("min", D("2.50"), None)
    for cid, word in (("C05", "Basic"), ("C06", "Reference"), ("C07", "GD&T"), ("C08", "no tolerance")):
        assert c[cid].kind == "not_checkable" and word in c[cid].not_checkable_reason
    assert c["C01"].special.is_special and c["C07"].special.cls == "SC" and not c["C02"].special.is_special
    assert all(ch.source_page == 2 and ch.source_document == "d.pdf" and ch.confidence > 0.5 for ch in c.values())
    assert r.part_number.value == "ABC-100" and r.revision.normalized == "B" and r.material.normalized == "AISI1045"
    assert r.revision.source_page == 1


def test_drawing_spec_text_column_and_special_in_name(make_doc):
    header = ["Characteristic No.", "Feature", "Specification", "Unit"]
    rows = [["C-1", "◆ Bore diameter", "20.00 +0.021/-0.000", "mm"], ["C-2", "Length", "40.0 ±0.15", "mm"]]
    r = run(make_doc("d.xlsx", "Engineering Drawing", META, header, rows))
    c = by_id(r.drawing_characteristics)
    assert c["C01"].name == "Bore diameter" and c["C01"].special.is_special
    assert (c["C01"].upper_tol, c["C01"].lower_tol) == (D("0.021"), D("0.000"))
    assert (c["C02"].upper_tol, c["C02"].lower_tol) == (D("0.15"), D("-0.15"))


def test_one_sided_tolerance_is_not_invented(make_doc):
    header = ["Char ID", "Dimension", "Nominal", "Upper Tol", "Lower Tol", "Unit"]
    r = run(make_doc("d.xlsx", "Engineering Drawing", META, header, [["C01", "Dia", "20.00", "+0.05", "", "mm"]]))
    c = r.drawing_characteristics[0]
    assert c.kind == "not_checkable" and c.lower_tol is None and "not assumed" in c.not_checkable_reason


def test_json_spec_is_a_drawing(tmp_path):
    import json

    p = tmp_path / "spec.json"
    spec = {"document_type": "engineering_drawing", "part_number": "ABC-100", "revision": "B",
            "characteristics": [{"characteristic_id": "C01", "name": "Dia", "nominal": "20.00", "upper_tol": "0.05",
                                 "lower_tol": "-0.05", "unit": "mm"}]}  # fmt: skip
    p.write_text(json.dumps(spec))
    r = run(p)
    assert r.doc_type.value == "engineering_drawing" and r.classification.method == "json_spec"
    ch = r.drawing_characteristics[0]
    assert ch.kind == "bilateral" and ch.nominal == D("20.00") and ch.method == "json_spec"
    assert r.revision.normalized == "B"


# --- inspection --------------------------------------------------------------------------------


def test_inspection_wide_keeps_every_sample_and_blanks(make_doc):
    header = ["Char ID", "Description", "Unit", "S1", "S2", "S3", "S4", "S5"]
    rows = [["C01", "Diameter", "mm", D("20.01"), D("20.02"), "", "OK", "20,05"]]
    r = run(make_doc("i.xlsx", "Dimensional Inspection Report", META, header, rows))
    ch = r.inspection_results[0]
    assert [s.sample_ref for s in ch.samples] == ["S1", "S2", "S3", "S4", "S5"]
    assert [s.value for s in ch.samples] == [D("20.01"), D("20.02"), None, None, D("20.05")]  # nothing invented
    assert ch.samples[3].raw == "OK" and ch.samples[2].raw is None
    assert ch.unit == "mm" and ch.source_page == 1


def test_inspection_long_layout_groups_samples(make_doc):
    header = ["Char ID", "Description", "Sample Ref", "Actual", "Unit"]
    rows = [["C01", "Dia", f"S{i}", D("20.0") + D(i) / 100, "mm"] for i in range(1, 6)] + [["C02", "Len", "S1", "55.5", "mm"]]
    r = run(make_doc("i.xlsx", "Dimensional Inspection Report", META, header, rows))
    c = by_id(r.inspection_results)
    assert len(c["C01"].samples) == 5 and len(c["C02"].samples) == 1
    assert c["C01"].samples[4].value == D("20.05") and c["C01"].samples[4].sample_ref == "S5"


def test_inspection_unit_from_header_and_value_suffix(make_doc):
    header = ["Char ID", "Description", "Sample 1", "Sample 2"]
    rows = [["C01", "Dia", "20.02 mm", "20.03 mm"]]
    r = run(make_doc("i.xlsx", "Dimensional Inspection Report", META, header, rows))
    assert r.inspection_results[0].unit == "mm" and r.inspection_results[0].samples[1].value == D("20.03")
    header = ["Char ID", "Description", "Measured (in)"]
    r = run(make_doc("j.xlsx", "Dimensional Inspection Report", META, header, [["C01", "Dia", "0.7874"]]))
    assert r.inspection_results[0].unit == "in"


def test_header_row_found_below_metadata_block(make_doc):
    header = ["Char ID", "Description", "Unit", "S1", "S2"]
    r = run(make_doc("i.xls", "Dimensional Inspection Report", META, header, [["C01", "Dia", "mm", D("1.5"), D("1.6")]],
                     top_blank=3))  # fmt: skip
    assert len(r.inspection_results) == 1 and r.part_number.value == "ABC-100"


# --- PFMEA, control plan, process flow, MTR ----------------------------------------------------


def test_pfmea_and_control_plan(make_doc):
    pf_header = ["Step No.", "Process Step", "Failure Mode", "Potential Effect", "Severity", "Occurrence", "Detection",
                 "Prevention Controls", "Detection Controls", "Characteristic Ref"]  # fmt: skip
    pf_rows = [["20", "Turning", "Incorrect hole diameter", "Leak", "8", "3", "5", "Tool offset", "Periodic manual inspection", "C-02"],
               ["", "", "Burr", "Cut", "4", "2", "3", "", "Visual", ""]]  # fmt: skip
    r = run(make_doc("p.xlsx", "Process FMEA", META, pf_header, pf_rows))
    assert r.doc_type.value == "pfmea" and len(r.pfmea_rows) == 2
    row = r.pfmea_rows[0]
    assert (row.step_no, row.severity, row.occurrence, row.detection, row.characteristic_ref_norm) == ("20", 8, 3, 5, "C02")
    assert r.pfmea_rows[1].step_no == "20" and r.pfmea_rows[1].confidence < row.confidence  # inherited step, lower confidence

    cp_header = ["Step No.", "Process Step", "Characteristic", "Specification", "Evaluation/Measurement Technique",
                 "Sample Size", "Frequency", "Control Method", "Reaction Plan"]  # fmt: skip
    cp_rows = [["20", "Turning", "Bore diameter", "20.00 ±0.05", "", "5", "", "SPC", "Stop and notify"]]
    r = run(make_doc("c.xlsx", "Control Plan", META, cp_header, cp_rows))
    assert r.doc_type.value == "control_plan"
    cp = r.control_plan_rows[0]
    assert cp.technique is None and cp.frequency is None and cp.reaction_plan == "Stop and notify"  # blanks stay None


def test_process_flow_table_and_text_lines(make_doc):
    r = run(make_doc("f.pdf", "Process Flow Diagram", META, ["Step No.", "Process Description", "Type"],
                     [["10", "Receiving inspection", "Inspection"], ["20", "CNC turning", "Operation"]]))  # fmt: skip
    assert [(s.step_no, s.description) for s in r.process_steps] == [("10", "Receiving inspection"), ("20", "CNC turning")]
    r = run(make_doc("g.pdf", "Process Flow Diagram", META, [], [], lines=["OP 10  Receiving inspection", "Step 20: CNC turning"]))
    assert [s.step_no for s in r.process_steps] == ["10", "20"] and r.process_steps[0].method == "regex"


def test_material_report(make_doc):
    r = run(make_doc("m.pdf", "Material Test Report", META, ["Property", "Value", "Unit"],
                     [["Carbon (C)", "0.45", "%"], ["Yield strength", "520", "MPa"]]))  # fmt: skip
    assert r.doc_type.value == "material_test_report" and r.material.normalized == "AISI1045"
    assert [(p.name, p.value, p.unit) for p in r.material_properties] == [("Carbon (C)", "0.45", "%"), ("Yield strength", "520", "MPa")]


def test_missing_header_fields_are_reported_not_filled(make_doc):
    r = run(make_doc("i.xlsx", "Dimensional Inspection Report", [("Supplier", "Acme")], ["Char ID", "Description", "S1"],
                     [["C01", "Dia", D("1.0")]]))  # fmt: skip
    assert r.part_number is None and r.revision is None
    assert any("Part number not found" in w for w in r.warnings)


# --- LLM fallbacks (mocked: no real API calls in tests) -----------------------------------------


def test_llm_header_fallback_accepts_only_text_found_in_document(make_doc, monkeypatch):
    path = make_doc("x.xlsx", "Dimensional Inspection Report", [("Item Code", "ZZ-9"), ("Variant Code", "D")],
                    ["Char ID", "Description", "S1"], [["C01", "Dia", D("1.0")]])  # fmt: skip
    monkeypatch.setattr(llm, "extract_json", lambda *a, **k: {"part_number": "ZZ-9", "revision": "Q", "supplier": None})
    r = run(path, use_llm=True)
    assert r.part_number.value == "ZZ-9" and r.part_number.method == "llm" and r.part_number.confidence <= 0.7
    assert r.revision is None  # "Q" is not in the document: a hallucination is discarded


def test_llm_column_mapping_fallback(make_doc, monkeypatch):
    header = ["Bubble", "Feature thing", "Spec text"]
    rows = [["1", "Bore", "20.00 ±0.05"], ["2", "Length", "40.0 ±0.15"]]
    path = make_doc("d.xlsx", "Engineering Drawing", META, header, rows)
    assert run(path).drawing_characteristics == []  # unknown headers: rules-only finds nothing...

    def fake(prompt, schema, system=None):
        if "Map each column" in prompt:
            return {"header_row": 5, "columns": {"0": "characteristic_id", "1": "name", "2": "spec", "9": "bogus"}}
        return {"part_number": None, "revision": None, "material": None, "supplier": None}

    monkeypatch.setattr(llm, "extract_json", fake)
    r = run(path, use_llm=True)  # ...the LLM maps columns only; numbers are still parsed by Python
    assert [c.characteristic_id_norm for c in r.drawing_characteristics] == ["C01", "C02"]
    assert r.drawing_characteristics[0].upper_tol == D("0.05") and r.drawing_characteristics[0].method == "llm"
    assert r.drawing_characteristics[0].confidence <= 0.6
