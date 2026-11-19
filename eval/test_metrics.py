import pytest
from metrics import field_accuracy, per_type_breakdown, precision_recall_f1


def test_field_accuracy():
    pred = [{"a": 1, "b": 2}, {"a": 1, "b": 3}]
    truth = [{"a": 1, "b": 2}, {"a": 2, "b": 3}]
    assert field_accuracy(pred, truth, ["a", "b"]) == {"a": 0.5, "b": 1.0}


def test_field_accuracy_length_mismatch():
    with pytest.raises(ValueError):
        field_accuracy([{}], [], ["a"])


def test_precision_recall_f1():
    m = precision_recall_f1([True, True, False, False], [True, False, True, False])
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == 0.5


def test_precision_recall_no_positives():
    m = precision_recall_f1([False, False], [False, False])
    assert m["precision"] == 0.0 and m["f1"] == 0.0


def test_per_type_breakdown():
    out = per_type_breakdown([True, False, True], ["x", "x", None])
    assert out == {"x": {"recall": 0.5, "caught": 1, "total": 2}}
