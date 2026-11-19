"""Reusable evaluation metrics."""

from collections import defaultdict


def field_accuracy(pred: list[dict], truth: list[dict], fields: list[str]) -> dict[str, float]:
    """Per-field exact-match accuracy over aligned lists of records."""
    if len(pred) != len(truth):
        raise ValueError("pred and truth must be the same length")
    if not pred:
        return {f: 0.0 for f in fields}
    pairs = list(zip(pred, truth, strict=True))
    return {f: sum(p.get(f) == t.get(f) for p, t in pairs) / len(pairs) for f in fields}


def precision_recall_f1(pred_flags: list[bool], true_flags: list[bool]) -> dict[str, float]:
    if len(pred_flags) != len(true_flags):
        raise ValueError("pred_flags and true_flags must be the same length")
    tp = sum(p and t for p, t in zip(pred_flags, true_flags, strict=True))
    fp = sum(p and not t for p, t in zip(pred_flags, true_flags, strict=True))
    fn = sum(not p and t for p, t in zip(pred_flags, true_flags, strict=True))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


def per_type_breakdown(
    pred_flags: list[bool], true_types: list[str | None]
) -> dict[str, dict[str, float]]:
    """Recall and counts per planted anomaly type (None = clean item)."""
    hit: dict[str, int] = defaultdict(int)
    total: dict[str, int] = defaultdict(int)
    for flagged, kind in zip(pred_flags, true_types, strict=True):
        if kind is None:
            continue
        total[kind] += 1
        hit[kind] += int(flagged)
    return {k: {"recall": hit[k] / total[k], "caught": hit[k], "total": total[k]} for k in total}
