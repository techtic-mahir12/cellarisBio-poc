"""Validation rules: the plan's worked examples plus the not-checked, one-sided and weak-control cases."""

from decimal import Decimal as D

from app import explain, matching
from app.rules import completeness, consistency, dimensional, fmea_cp
from app.schemas import (
    Classification,
    ControlPlanRow,
    DocType,
    DocumentResult,
    DrawingChar,
    Finding,
    HeaderField,
    InspectionChar,
    PfmeaRow,
    ProcessStep,
    Sample,
    SpecialChar,
)  # fmt: skip


def doc(name: str, dt: DocType, **kw) -> DocumentResult:
    return DocumentResult(filename=name, file_type="pdf", classification=Classification(
        doc_type=dt, confidence=0.9, method="keyword"), **kw)  # fmt: skip


def hdr(name, value, norm, page=1):
    return HeaderField(source_document=name, source_page=page, value=value, normalized=norm)


def drawing_char(cid, name, kind="bilateral", **kw):
    return DrawingChar(source_document="Drawing.pdf", source_page=2, characteristic_id=cid,
                       characteristic_id_norm=cid, name=name, kind=kind, unit="mm", **kw)  # fmt: skip


def inspection(cid, name, values, unit="mm"):
    return InspectionChar(source_document="Insp.xlsx", source_page=1, characteristic_id=cid,
                          characteristic_id_norm=cid, name=name, unit=unit,
                          samples=[Sample(sample_ref=f"S{i}", value=D(v) if v is not None else None,
                                          raw=v, source_page=1) for i, v in enumerate(values, 1)])  # fmt: skip


def dim_run(chars, results_chars):
    d = doc("Drawing.pdf", DocType.ENGINEERING_DRAWING, drawing_characteristics=chars)
    i = doc("Insp.xlsx", DocType.DIMENSIONAL_INSPECTION_REPORT, inspection_results=results_chars)
    return dimensional.run([d, i])


def test_doc_example_20_08_against_19_95_to_20_05_is_plus_0_03_above_upper_high():
    c = drawing_char("C01", "Diameter", nominal=D("20.00"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    findings, _ = dim_run([c], [inspection("C01", "Diameter", ["20.01", "20.08", "19.96"])])
    (f,) = findings
    assert f.type == "out_of_tolerance" and f.priority == "High"
    assert f.facts["failing_samples"] == "S2: measured 20.08, 0.03 mm above upper limit"
    assert f.facts["drawing_limits"] == "19.95 to 20.05 mm" and f.facts["samples_failing"] == "1"
    assert {e.document for e in f.evidence} == {"Drawing.pdf", "Insp.xlsx"}
    assert all(e.page is not None for e in f.evidence)


def test_every_sample_is_checked_and_all_failures_listed():
    c = drawing_char("C01", "Length", nominal=D("50.00"), upper_tol=D("0.10"), lower_tol=D("-0.10"))
    findings, _ = dim_run([c], [inspection("C01", "Length", ["49.85", "50.00", "50.30", "50.10", "49.90"])])
    (f,) = findings
    assert f.facts["samples_checked"] == "5" and f.facts["samples_failing"] == "2"
    assert "S1: measured 49.85, 0.05 mm below lower limit" in f.facts["failing_samples"]
    assert "S3: measured 50.30, 0.2 mm above upper limit" in f.facts["failing_samples"]


def test_on_the_limit_is_a_pass_and_decimal_has_no_float_error():
    c = drawing_char("C01", "Dia", nominal=D("0.3"), upper_tol=D("0.1"), lower_tol=D("-0.1"))
    findings, _ = dim_run([c], [inspection("C01", "Dia", ["0.4", "0.2"])])  # 0.3+0.1 is exactly 0.4
    assert findings == []


def test_limit_min_and_max_one_sided():
    mn = drawing_char("C02", "Wall", kind="min", lower_limit=D("2.50"))
    mx = drawing_char("C03", "Ra", kind="max", upper_limit=D("1.60"))
    findings, _ = dim_run([mn, mx], [inspection("C02", "Wall", ["2.60", "2.45"]), inspection("C03", "Ra", ["1.5", "1.7"])])
    by = {f.facts["characteristic_id"]: f for f in findings}
    assert "S2: measured 2.45, 0.05 mm below lower limit" in by["C02"].facts["failing_samples"]
    assert "S2: measured 1.7, 0.1 mm above upper limit" in by["C03"].facts["failing_samples"]
    lim = drawing_char("C04", "Hole", kind="limits", lower_limit=D("7.62"), upper_limit=D("7.72"))
    ok, _ = dim_run([lim], [inspection("C04", "Hole", ["7.62", "7.72"])])
    assert ok == []


def test_units_are_normalised_before_comparing():
    c = drawing_char("C01", "Dia", nominal=D("25.4"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    ok, _ = dim_run([c], [inspection("C01", "Dia", ["1.000"], unit="in")])
    assert ok == []
    um = DrawingChar(source_document="Drawing.pdf", source_page=1, characteristic_id_norm="C02", name="Ra",
                     kind="max", unit="um", upper_limit=D("1.6"))  # fmt: skip
    bad, _ = dim_run([um], [inspection("C02", "Ra", ["1700"], unit="nm")])  # unknown unit: not guessed
    assert bad == []


def test_not_checkable_items_are_not_checked_never_passed():
    gdt = drawing_char("C05", "Position", kind="not_checkable", not_checkable_reason="GD&T position callout")
    ref = drawing_char("C06", "Shoulder", kind="not_checkable", not_checkable_reason="reference dimension")
    findings, nc = dim_run([gdt, ref], [inspection("C05", "Position", ["0.02"])])
    reasons = {n.characteristic_id: n.reason for n in nc}
    assert "GD&T" in reasons["C05"] and "reference" in reasons["C06"]
    assert [f.facts["characteristic_id"] for f in findings] == []  # C06: reference items need no result


def test_missing_characteristic_and_special_priority():
    a = drawing_char("C01", "Dia", nominal=D("20"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    b = drawing_char("C02", "Bore", nominal=D("10"), upper_tol=D("0.05"), lower_tol=D("-0.05"),
                     special=SpecialChar(is_special=True, cls="CC", raw="CC"))  # fmt: skip
    findings, _ = dim_run([a, b], [inspection("C09", "Unrelated", ["1.0"])])
    assert {f.facts["characteristic_id"]: f.priority for f in findings} == {"C01": "Medium", "C02": "High"}


def test_blank_and_non_numeric_results_are_flagged_not_guessed():
    c = drawing_char("C01", "Dia", nominal=D("20"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    insp = inspection("C01", "Dia", ["20.01", None, "20.02"])
    insp.samples[1].raw = "n/a"
    findings, _ = dim_run([c], [insp])
    assert [f.type for f in findings] == ["unreadable_measurement"]
    assert "S2='n/a'" in findings[0].facts["values_found"]


def test_inspection_matched_by_name_when_ids_differ():
    c = drawing_char("C01", "Bore diameter", nominal=D("20"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    i = inspection("7", "Bore diameter", ["20.09"])
    i.characteristic_id_norm = "C07"
    findings, _ = dim_run([c], [i])
    assert [f.type for f in findings] == ["out_of_tolerance"]


# --- consistency / completeness ------------------------------------------------------------------


def test_revision_mismatch_doc_example_is_high_and_cites_both_documents():
    d = doc("Drawing.pdf", DocType.ENGINEERING_DRAWING, part_number=hdr("Drawing.pdf", "ABC-100", "ABC100"),
            revision=hdr("Drawing.pdf", "B", "B", 1))  # fmt: skip
    i = doc("Insp.xlsx", DocType.DIMENSIONAL_INSPECTION_REPORT, part_number=hdr("Insp.xlsx", "ABC 100", "ABC100"),
            revision=hdr("Insp.xlsx", "A", "A", 3))  # fmt: skip
    (f,) = consistency.header_findings([d, i])
    assert f.type == "revision_mismatch" and f.priority == "High"
    assert [(e.document, e.page) for e in f.evidence] == [("Drawing.pdf", 1), ("Insp.xlsx", 3)]
    assert f.facts["expected"] == "B" and f.facts["found"] == "A"


def test_missing_values_are_skipped_not_invented_and_user_part_number_is_checked():
    d = doc("Drawing.pdf", DocType.ENGINEERING_DRAWING, part_number=hdr("Drawing.pdf", "ABC-100", "ABC100"))
    i = doc("Insp.xlsx", DocType.DIMENSIONAL_INSPECTION_REPORT)  # no part number extracted
    assert consistency.header_findings([d, i], "ABC-100") == []
    (f,) = consistency.header_findings([d, i], "XYZ-9")
    assert f.type == "part_number_mismatch" and f.evidence[0].document == "Upload form"


def test_special_flags_compared_only_where_the_document_has_a_marker_column():
    sc = SpecialChar(is_special=True, cls="CC", raw="CC")
    dr = doc("Drawing.pdf", DocType.ENGINEERING_DRAWING, drawing_characteristics=[
        drawing_char("C01", "Bore diameter", nominal=D("10"), upper_tol=D("1"), lower_tol=D("-1"), special=sc),
        drawing_char("C02", "Outer diameter", nominal=D("20"), upper_tol=D("1"), lower_tol=D("-1"), special=sc)])  # fmt: skip

    def row(fm, special):
        return PfmeaRow(source_document="PFMEA.xlsx", source_page=1, failure_mode=fm, special=special)

    with_marker = doc("PFMEA.xlsx", DocType.PFMEA, pfmea_rows=[row("Incorrect bore diameter", SpecialChar()),
                                                                row("Incorrect outer diameter", sc)])  # fmt: skip
    (f,) = consistency.special_findings([dr, with_marker])
    assert f.type == "special_char_inconsistent" and f.facts["characteristic_id"] == "C01"
    no_marker = doc("PFMEA.xlsx", DocType.PFMEA, pfmea_rows=[row("Incorrect bore diameter", SpecialChar())])
    assert consistency.special_findings([dr, no_marker]) == []  # no marker column: not comparable


def test_pfd_step_missing_in_pfmea():
    pfd = doc("PFD.pdf", DocType.PROCESS_FLOW_DIAGRAM, process_steps=[
        ProcessStep(source_document="PFD.pdf", source_page=1, step_no="20", description="CNC turning"),
        ProcessStep(source_document="PFD.pdf", source_page=1, step_no="40", description="Milling and deburring")])  # fmt: skip
    pf = doc("PFMEA.xlsx", DocType.PFMEA, pfmea_rows=[PfmeaRow(source_document="PFMEA.xlsx", source_page=1,
             step_no="20", process_step="Turning", failure_mode="x")])  # fmt: skip
    (f,) = consistency.pfd_pfmea_findings([pfd, pf])
    assert f.type == "pfd_pfmea_gap" and f.facts["step_no"] == "40"


def test_completeness_required_types_and_unreadable_document():
    d = doc("Drawing.pdf", DocType.ENGINEERING_DRAWING)
    found = completeness.run([d])
    assert {f.facts["document_type"] for f in found} == {"Process flow diagram", "PFMEA", "Control plan",
                                                         "Dimensional inspection report", "Material test report"}
    scan = DocumentResult(filename="Cert.pdf", file_type="pdf", status="no_text_extracted", status_message="scanned",
                          classification=Classification(doc_type=None, confidence=0, method="none"))  # fmt: skip
    again = completeness.run([d, scan])
    assert any(f.type == "document_not_machine_readable" for f in again)
    assert sum(f.type == "missing_document" for f in again) == 4  # the scan may explain one missing type


# --- PFMEA vs Control Plan ----------------------------------------------------------------------


def pr(fm, sev, step="20", det=None):
    return PfmeaRow(source_document="PFMEA.xlsx", source_page=1, step_no=step, process_step="Drilling",
                    failure_mode=fm, severity=sev, detection_controls=det)  # fmt: skip


def cr(ch, step="20", tech="CMM", freq="1/h", react="Stop"):
    return ControlPlanRow(source_document="CP.xlsx", source_page=1, step_no=step, characteristic=ch,
                          technique=tech, frequency=freq, reaction_plan=react)  # fmt: skip


def fc(pfmea_rows, cp_rows):
    return fmea_cp.run([doc("PFMEA.xlsx", DocType.PFMEA, pfmea_rows=pfmea_rows),
                        doc("CP.xlsx", DocType.CONTROL_PLAN, control_plan_rows=cp_rows)])  # fmt: skip


def test_doc_example_incorrect_hole_diameter_s8_without_control_is_a_high_gap():
    findings = fc([pr("Incorrect hole diameter", 8)], [cr("Surface roughness")])
    gap = [f for f in findings if f.type == "fmea_cp_gap"]
    assert len(gap) == 1 and gap[0].priority == "High" and gap[0].facts["severity"] == "8"
    assert gap[0].evidence[0].document == "PFMEA.xlsx" and gap[0].evidence[0].page == 1


def test_gap_priority_follows_severity_config():
    findings = fc([pr("Incorrect hole diameter", 8), pr("Part scratched", 6), pr("Label crooked", 3)], [cr("Weight")])
    got = {f.facts["failure_mode"]: f.priority for f in findings if f.type == "fmea_cp_gap"}
    assert got == {"Incorrect hole diameter": "High", "Part scratched": "Medium", "Label crooked": "Low"}


def test_renamed_terms_still_match_and_weak_control_is_flagged():
    findings = fc([pr("Incorrect outer diameter", 7), pr("Wall thickness out of specification", 6)],
                  [cr("OD"), cr("Min wall", tech="", freq="")])  # fmt: skip
    assert [f.type for f in findings] == ["weak_control"]
    assert findings[0].facts["missing"] == "technique, frequency"


def test_generic_word_alone_is_not_a_match_and_control_without_pfmea_is_reported():
    findings = fc([pr("Incorrect bore diameter", 9)], [cr("Cross hole diameter")])
    assert sorted(f.type for f in findings) == ["cp_without_pfmea", "fmea_cp_gap"]


def test_matching_threshold_and_llm_below_confidence_stays_unmatched(monkeypatch):
    assert matching.text_score("Incorrect outer diameter", "Outside diameter") == 1.0
    assert matching.text_score("Bore diameter", "Cross hole diameter") < 0.6
    monkeypatch.setattr("app.llm.extract_json", lambda *a, **k: {"pairs": [
        {"left": 0, "right": 0, "confidence": 0.4, "rationale": "maybe"}]})  # fmt: skip
    assert matching.llm_match(["a"], ["b"], "x", use_llm=True) == []
    monkeypatch.setattr("app.llm.extract_json", lambda *a, **k: {"pairs": [
        {"left": 0, "right": 0, "confidence": 0.9, "rationale": "same feature"}]})  # fmt: skip
    (m,) = matching.llm_match(["a"], ["b"], "x", use_llm=True)
    assert m.method == "llm" and m.rationale == "same feature"


# --- explanations: LLM text is accepted only when its numbers match the facts ----------------------


def oot_finding() -> Finding:
    c = drawing_char("C01", "Diameter", nominal=D("20.00"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
    findings, _ = dim_run([c], [inspection("C01", "Diameter", ["20.08"])])
    return findings[0]


def test_template_explanation_has_only_fact_numbers():
    f = oot_finding()
    explain.explain_findings([f], use_llm=False)
    assert f.explanation_source == "template" and "0.03" in f.explanation
    assert explain.numbers_ok(f, f.explanation, f.action)


def test_llm_explanation_with_a_changed_or_extra_number_falls_back_to_template(monkeypatch):
    f = oot_finding()
    bad = {"items": [{"id": 0, "explanation": "Sample S1 measured 20.08, which is 0.3 above the limit.", "action": "Check."}]}
    monkeypatch.setattr("app.llm.extract_json", lambda *a, **k: bad)
    explain.explain_findings([f], use_llm=True)
    assert f.explanation_source == "template"
    extra = {"items": [{"id": 0, "explanation": "20.08 vs 20.05 limit, 2 other parts too.", "action": "Check."}]}
    monkeypatch.setattr("app.llm.extract_json", lambda *a, **k: extra)
    explain.explain_findings([f], use_llm=True)
    assert f.explanation_source == "template"


def test_llm_explanation_with_exact_numbers_is_used_in_one_call(monkeypatch):
    f, g = oot_finding(), oot_finding()
    calls = []

    def fake(*a, **k):
        calls.append(1)
        return {"items": [{"id": 0, "explanation": "S1 measured 20.08 against an upper limit of 20.05.",
                           "action": "Ask the supplier to confirm."},
                          {"id": 1, "explanation": "Measured 20.08, 0.03 mm above.", "action": "Contain."}]}  # fmt: skip

    monkeypatch.setattr("app.llm.extract_json", fake)
    explain.explain_findings([f, g], use_llm=True)
    assert len(calls) == 1 and f.explanation_source == "llm" and g.explanation_source == "llm"


def test_unreadable_tables_give_one_comparison_finding_not_dozens_of_false_ones():
    pf = [pr(f"Failure {n}", 6, step=str(n)) for n in range(6)]
    findings = fc(pf, [cr("Zzz")])
    assert [f.type for f in findings] == ["comparison_not_possible"]
    assert fc(pf, []) [0].type == "comparison_not_possible"
    chars = [drawing_char(f"C{n:02d}", f"Feature {n}", nominal=D("10"), upper_tol=D("1"), lower_tol=D("-1")) for n in range(5)]
    findings, _ = dim_run(chars, [inspection("Q9", "Other thing", ["1"])])
    assert [f.type for f in findings] == ["comparison_not_possible"]


def test_most_characteristics_failing_at_once_is_reported_as_a_misread_not_as_defects():
    chars = [drawing_char(f"C{n:02d}", f"Feature {n}", nominal=D("20"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
             for n in range(5)]  # fmt: skip
    sample_numbers = [inspection(f"C{n:02d}", f"Feature {n}", ["1", "2", "3"]) for n in range(5)]  # misread column
    findings, _ = dim_run(chars, sample_numbers)
    assert [f.type for f in findings] == ["comparison_not_possible"]
    assert "misread" in findings[0].facts["reason"]


def test_one_real_out_of_tolerance_among_many_good_characteristics_is_still_reported():
    chars = [drawing_char(f"C{n:02d}", f"Feature {n}", nominal=D("20"), upper_tol=D("0.05"), lower_tol=D("-0.05"))
             for n in range(5)]  # fmt: skip
    results = [inspection(f"C{n:02d}", f"Feature {n}", ["20.01", "20.08" if n == 2 else "20.00"]) for n in range(5)]
    findings, _ = dim_run(chars, results)
    assert [(f.type, f.facts["characteristic_id"]) for f in findings] == [("out_of_tolerance", "C02")]
