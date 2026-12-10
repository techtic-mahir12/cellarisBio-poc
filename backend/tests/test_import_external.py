"""The external-dataset converter produces a directory the adapters load (skipped if the source is absent)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

SRC = Path(
    os.environ.get(
        "EXTERNAL_DATA_SRC", "/home/techtic/Public/agent/poc/CellarisBio_POC_synthetic_data/data"
    )
)
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_external_data.py"

pytestmark = pytest.mark.skipif(not (SRC / "dev" / "fixtures").exists(), reason="external source absent")


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("import_external_data", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path_factory.mktemp("ext")
    mod.convert_split(SRC / "dev", out / "dev", "dev")
    return out / "dev", mod


def test_adapters_load_converted_dataset(converted):
    from app.engine.adapters import load_bundle

    d, _ = converted
    b = load_bundle(d)
    assert len(b.records) > 300
    assert len(b.events) > 3000
    assert len(b.threads) == 120
    assert len(b.campaigns) > 5
    assert b.enrollments and b.webinar and b.conference["csv_rows"] and b.chatbot["conversations"]
    assert {r.platform for r in b.records} >= {"apollo", "instantly", "ses", "zoom", "conference"}
    last = max(e.ts for e in b.events).date()
    assert b.as_of > last


def test_truth_isolated_and_idempotent(converted):
    d, mod = converted
    assert not (d / "truth").exists()
    if (SRC / "dev" / "truth").exists():
        assert (d / "truth_external").is_dir()
    before = (d / "fixtures" / "apollo.json").read_bytes()
    mod.convert_split(SRC / "dev", d, "dev")
    assert (d / "fixtures" / "apollo.json").read_bytes() == before


def test_thread_shape(converted):
    from app.engine.adapters import load_bundle

    d, _ = converted
    for t in load_bundle(d).threads:
        assert t.contact_email and t.messages
        assert {m.direction for m in t.messages} <= {"inbound", "outbound"}
        assert t.messages[0].direction == "outbound"
