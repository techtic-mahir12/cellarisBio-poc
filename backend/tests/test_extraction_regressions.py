"""Regressions for the GPT-4o run: invalid JSON replies, borderless PDF tables split mid-word, and a
PFMEA 'Current Detection' text column read as the detection rating. Files are built here; nothing is
read from data/test."""

from decimal import Decimal as D

import pytest

from app import extract, llm, tables
from app.classify import classify
from app.structure import structure_document

META = [("PN", "LMN-1042"), ("Revision Level", "A"), ("Mfr", "Meridian Metalworks"),
        ("Inspection date", "2026-03-14"), ("Gauge ID", "CMM-07")]  # fmt: skip


def run(path, use_llm=False):
    ex = extract.extract_file(path)
    return structure_document(ex, classify(ex, use_llm), use_llm)


# --- 1. JSON replies ----------------------------------------------------------------------------


def test_fenced_json_reply_is_parsed():
    assert llm.parse_json_reply('```json\n{"header_row": 6, "columns": {"1": "name"}}\n```') == {
        "header_row": 6, "columns": {"1": "name"}}  # fmt: skip


def test_extract_json_asks_the_api_for_json_mode(monkeypatch):
    seen = {}

    def fake(prompt, system=None, max_tokens=1024, json_mode=False):
        seen["json_mode"] = json_mode
        return '{"ok": true}'

    monkeypatch.setattr(llm, "complete", fake)
    assert llm.extract_json("p", "{}") == {"ok": True} and seen["json_mode"] is True


def test_invalid_json_from_the_model_means_no_mapping_not_a_crash(monkeypatch):
    bad = '```json\n{"header_row": 0, "columns": {"0": null, "1": characteristic_id}}\n```'  # GPT-4o reply seen in the eval
    monkeypatch.setattr(llm, "complete", lambda *a, **k: bad)
    table = [["Pos.", "Feature Name", "Sample #", "Reading"], ["1.0", "Dia", "1", "20.01"], ["1.0", "Dia", "2", "20.02"]]
    assert tables.llm_column_map(table, "inspection") is None


# --- 2. borderless PDF tables -------------------------------------------------------------------


def test_borderless_pdf_keeps_multi_word_cells_whole(make_doc):
    rows = [["1.0", "Outer diameter", "1", "39.450", "mm"], ["1.0", "Outer diameter", "2", "39.432", "mm"],
            ["2.0", "Bore diameter", "1", "11.887", "mm"], ["2.0", "Bore diameter", "2", "11.874", "mm"]]  # fmt: skip
    path = make_doc("insp.pdf", "Dimensional Inspection Report", META,
                    ["Pos.", "Feature Name", "Sample #", "Reading", "Units"], rows, grid=False)  # fmt: skip
    ex = extract.extract_file(path)
    table = ex.pages[0].tables[0]
    assert ["Pos.", "Feature Name", "Sample #", "Reading", "Units"] in table
    assert ["1.0", "Outer diameter", "1", "39.450", "mm"] in table
    assert not any("PN" in c for r in table for c in r)  # metadata lines stay out of the table


def test_borderless_pdf_inspection_values_read_after_llm_maps_unknown_headers(make_doc, monkeypatch):
    rows = [["1.0", "Outer diameter", "1", "39.450", "mm"], ["1.0", "Outer diameter", "2", "39.432", "mm"],
            ["2.0", "Bore diameter", "1", "11.887", "mm"]]  # fmt: skip
    path = make_doc("insp.pdf", "Dimensional Inspection Report", META,
                    ["Pos.", "Feature Name", "Sample #", "Reading", "Units"], rows, grid=False)  # fmt: skip
    reply = '{"header_row": 0, "columns": {"0": "characteristic_id", "1": "name", "2": "sample_ref", "3": "measured", "4": "unit"}}'
    monkeypatch.setattr(llm, "complete", lambda *a, **k: reply)
    r = run(path, use_llm=True)
    by = {c.name: c for c in r.inspection_results}
    assert [s.value for s in by["Outer diameter"].samples] == [D("39.450"), D("39.432")]
    assert by["Outer diameter"].unit == "mm" and by["Bore diameter"].samples[0].value == D("11.887")


def test_borderless_pdf_header_cell_wrapped_onto_two_lines_is_joined():
    from app.extract import _continues, _merge_wrapped

    header = [(36.0, "Balloon"), (133.7, "Characteristic"), (231.5, "Unit"), (329.2, "Pc 1")]
    wrapped = [(133.7, "Name")]
    assert _continues(header, wrapped, 4.0)
    assert _merge_wrapped(header, wrapped, 4.0)[1] == (133.7, "Characteristic Name")
    assert not _continues(header, [(30.0, "Inspector: J. Doe")], 4.0)  # a footer line ends the table


def test_grid_pdf_tables_are_unchanged(make_doc):
    path = make_doc("d.pdf", "Engineering Drawing", META, ["Char ID", "Dimension", "Nominal"], [["C01", "Outer diameter", "20.00"]])
    assert ["C01", "Outer diameter", "20.00"] in extract.extract_file(path).pages[0].tables[0]


# --- 3. PFMEA rating columns --------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["xlsx", "xls"])
def test_detection_control_text_is_not_read_as_the_detection_rating(make_doc, fmt):
    header = ["Operation No.", "Operation Description", "Failure Mode", "Failure Effect", "Severity Rating",
              "Failure Cause", "Occurrence Rating", "Current Prevention", "Current Detection", "Detection Rating"]  # fmt: skip
    rows = [["20", "Turning", "Incorrect outer diameter", "Leak", 7, "Tool wear", 3, "Tool offset check", "CMM inspection", 4],
            ["30", "Drilling", "Incorrect hole diameter", "Leak", 8, "Drill wear", 2, "Tool life", "Go/no-go gauge", 3]]  # fmt: skip
    r = run(make_doc(f"pfmea.{fmt}", "Process FMEA", [("Part Number", "X-1")], header, rows))
    p = r.pfmea_rows[0]
    assert (p.severity, p.occurrence, p.detection) == (7, 3, 4)
    assert p.detection_controls == "CMM inspection"


def test_rating_column_with_text_and_no_numeric_alternative_is_left_empty():
    table = [["Step", "Failure Mode", "Severity", "Effect"], ["10", "Wrong part", "high", "x"], ["20", "Burr", "low", "y"]]
    cm = tables.find_column_map(table, "pfmea")
    assert cm is not None and "severity" not in cm.fields  # never parse "high" as a number


# --- 4/5. long-layout sample numbers are never measurements; misreads are not defects ---------------


def test_llm_sample_label_in_a_long_layout_becomes_the_sample_reference(monkeypatch):
    table = [["Pos.", "Feature Name", "Sample #", "Reading", "Units"], ["1.0", "Dia", "1", "20.01", "mm"],
             ["1.0", "Dia", "2", "20.02", "mm"]]  # fmt: skip
    reply = '{"header_row": 0, "columns": {"0": "characteristic_id", "1": "name", "2": "sample", "3": "measured", "4": "unit"}}'
    monkeypatch.setattr(llm, "complete", lambda *a, **k: reply)  # the GPT-4o mapping seen in the eval
    cm = tables.llm_column_map(table, "inspection")
    assert cm.samples == {} and cm.cols[2] == "sample_ref" and cm.cols[3] == "measured"


def test_llm_names_only_the_columns_the_rules_left_unmapped(monkeypatch):
    table = [["Process No.", "Characteristic", "Specification", "Evaluation Technique", "Reaction Plan"],
             ["10", "Material certificate", "Per WI", "Certificate review", "Quarantine"],
             ["20", "OD", "20 ±0.05", "Micrometer", "Stop"], ["30", "Bore", "10 ±0.02", "CMM", "Stop"]]  # fmt: skip
    rules = tables.find_column_map(table, "control_plan")
    assert rules is not None and 3 not in rules.cols  # the rules do not know "Evaluation Technique"
    # the model also tries to rename a column the rules already mapped: that must be ignored
    reply = '{"header_row": 0, "columns": {"0": "step_no", "1": "process_step", "3": "technique"}}'
    monkeypatch.setattr(llm, "complete", lambda *a, **k: reply)
    (mt,) = tables.collect_tables([extract.Page(page=1, text="", tables=[table])], "control_plan", use_llm=True)
    assert mt.cmap.cols[3] == "technique" and mt.cmap.cols[1] == "characteristic"


def test_no_llm_call_when_the_rules_map_every_header(monkeypatch):
    table = [["Step No.", "Characteristic", "Measurement Technique", "Frequency"], ["10", "OD", "CMM", "1/h"],
             ["20", "Bore", "Gauge", "1/h"], ["30", "Len", "Caliper", "1/h"]]  # fmt: skip
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no call expected")))
    assert tables.collect_tables([extract.Page(page=1, text="", tables=[table])], "control_plan", use_llm=True)
