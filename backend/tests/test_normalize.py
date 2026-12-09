from decimal import Decimal

import pytest

from app.normalize import (
    normalize_char_id,
    normalize_material,
    normalize_part_number,
    normalize_revision,
    normalize_step_no,
    normalize_unit,
    parse_decimal,
    parse_int,
    parse_spec,
    parse_special,
    split_name_marker,
    to_mm,
)

D = Decimal


@pytest.mark.parametrize("raw,expected", [("abc 100", "ABC100"), ("ABC-100", "ABC100"), ("abc_100", "ABC100"), ("", None)])
def test_part_number(raw, expected):
    assert normalize_part_number(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [("B", "B"), ("Rev. B", "B"), ("REV-B", "B"), ("Revision 02", "2"), ("02", "2"), ("B (2024-01-05)", "B"), (None, None)],
)
def test_revision(raw, expected):
    assert normalize_revision(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [("C01", "C01"), ("C-1", "C01"), ("1", "C01"), ("Balloon 3", "C03"), ("#07", "C07"), ("A12", "C12"), ("2.0", "C02"), ("2.1", "2.1"), (None, None)],
)
def test_char_id(raw, expected):
    assert normalize_char_id(raw) == expected


def test_material_keeps_different_grades_different():
    assert normalize_material("AISI 1045") == normalize_material("AISI-1045")
    assert normalize_material("AISI 1045") != normalize_material("AISI 4140")


def test_step_no():
    assert normalize_step_no("OP 10") == "10"
    assert normalize_step_no("010") == "10"


def test_decimal_is_exact_not_float():
    assert parse_decimal("20.05") == D("20.05")
    assert str(parse_decimal("20.00")) == "20.00"  # trailing zeros survive
    assert parse_decimal("20,05") == D("20.05")
    assert parse_decimal("20.02 mm") == D("20.02")
    assert parse_decimal("−0.03") == D("-0.03")
    assert parse_decimal("OK") is None and parse_decimal("") is None and parse_decimal(None) is None
    assert parse_int("8") == 8 and parse_int("8.5") is None


def test_units():
    assert normalize_unit("MM") == "mm" and normalize_unit("µm") == "um" and normalize_unit("Inches") == "in"
    assert normalize_unit("furlong") is None
    assert to_mm(D("1"), "in") == D("25.4")  # exact, no float error
    assert to_mm(D("1000"), "um") == D("1.000")
    assert to_mm(D("1"), "furlong") is None


@pytest.mark.parametrize(
    "text,kind,nominal,up,lo,ll,ul",
    [
        ("20.00 ±0.05", "bilateral", D("20.00"), D("0.05"), D("-0.05"), None, None),
        ("20.00 +0.05/-0.03", "bilateral", D("20.00"), D("0.05"), D("-0.03"), None, None),
        ("19.95 / 20.05", "limits", None, None, None, D("19.95"), D("20.05")),
        ("19.95 – 20.05", "limits", None, None, None, D("19.95"), D("20.05")),
        ("6.30 max", "max", None, None, None, None, D("6.30")),
        ("min 2.50", "min", None, None, None, D("2.50"), None),
        ("Ra ≤ 1.6 µm", "max", None, None, None, None, D("1.6")),
        ("Ø20.00 ±0.05 mm", "bilateral", D("20.00"), D("0.05"), D("-0.05"), None, None),
    ],
)
def test_spec_styles(text, kind, nominal, up, lo, ll, ul):
    sp = parse_spec(text)
    assert (sp.kind, sp.nominal, sp.upper_tol, sp.lower_tol, sp.lower_limit, sp.upper_limit) == (kind, nominal, up, lo, ll, ul)


@pytest.mark.parametrize(
    "text,reason_part",
    [
        ("(45.0)", "Reference"),
        ("50.00 BASIC", "Basic"),
        ("POS ⌀ 0.10 A B", "GD&T"),
        ("⌖ ⌀ 0.10 A B", "GD&T"),
        ("20.00", "no tolerance"),  # nominal only: never assume a tolerance
        ("see note 3", "Unrecognised"),
        ("", "No specification"),
    ],
)
def test_spec_not_checkable_has_reason(text, reason_part):
    sp = parse_spec(text)
    assert sp.kind == "not_checkable" and reason_part in sp.reason


def test_spec_units_are_captured():
    assert parse_spec("Ra ≤ 1.6 µm").unit_raw == "µm"
    assert parse_spec("19.95 – 20.05 mm").unit_raw == "mm"


@pytest.mark.parametrize(
    "cell,is_special,cls",
    [("◆", True, "special"), ("SC", True, "SC"), ("CC", True, "CC"), ("Critical", True, "CC"), ("Y", True, "special"),
     ("-", False, None), ("", False, None), ("N", False, None)],
)
def test_special_markers(cell, is_special, cls):
    sc = parse_special(cell)
    assert sc.is_special is is_special and sc.cls == cls


def test_unknown_special_marker_is_flagged_not_guessed():
    sc = parse_special("KX")
    assert sc.is_special is False and sc.recognised is False and sc.raw == "KX"


def test_marker_in_name():
    assert split_name_marker("◆ Bore diameter")[0] == "Bore diameter"
    assert split_name_marker("◆ Bore diameter")[1].is_special
    assert split_name_marker("Bore diameter") == ("Bore diameter", None)
