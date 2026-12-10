"""Automatic gate for paraphrased thread messages (scripts/gen/paraphrase.py). SYNTHETIC, no API calls."""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from gen import paraphrase as pp  # noqa: E402

CFG = yaml.safe_load((ROOT / "config" / "paraphrase.yaml").read_text())["checks"]
DISCLAIMER = "-- \nThis email may contain confidential information intended only for the named recipient."
ORIGINAL = (
    "Hello Elmar,\n\nYes, we have a need here. We run about 40 compounds a month and our current readout "
    "is limited. Please send the OTI details to anna@uni.example.\n\n> We help screening groups working on "
    "fragment-based lead discovery.\n\nTheodora Vasquez\nVP Research, Emberlyn University Laboratory\n\n"
    + DISCLAIMER
)
GOOD = (
    "Hi Elmar,\n\nThis is relevant for us. Roughly 40 compounds go through our lab each month, and the "
    "readout we use today falls short. Could you forward the OTI details to anna@uni.example?\n\n"
    "> We help screening groups working on fragment-based lead discovery.\n\n"
    "Theodora Vasquez\nVP Research, Emberlyn University Laboratory\n\n" + DISCLAIMER
)


def test_good_rewrite_passes():
    assert pp.check_rewrite(ORIGINAL, GOOD, CFG) == []


def test_split_body_parts():
    p = pp.split_body(ORIGINAL, CFG)
    assert p.quoted == ["> We help screening groups working on fragment-based lead discovery."]
    assert p.tail.startswith("-- ") and "confidential" in p.tail
    assert "Theodora Vasquez" in p.new_text and "> We help" not in p.new_text


def test_each_gate_fires():
    cases = {
        "email": GOOD.replace("anna@uni.example", "anna@other.example"),
        "number": GOOD.replace("40 compounds", "forty compounds"),
        "product": GOOD.replace("OTI details", "platform details"),
        "quoted": GOOD.replace("> We help screening", "> We assist screening"),
        "disclaimer": GOOD.replace("named recipient.", "named person."),
        "signer": GOOD.replace("VP Research, Emberlyn University Laboratory", "Research VP, Emberlyn"),
        "empty": "   ",
    }
    for name, bad in cases.items():
        assert pp.check_rewrite(ORIGINAL, bad, CFG), f"{name} should fail the gate"
    assert pp.check_rewrite(ORIGINAL, None, CFG) == ["empty or non-text rewrite"]


def test_too_close_to_template_wording_fails():
    near = ORIGINAL.replace("Yes,", "Yes.")
    assert any("too close" in p for p in pp.check_rewrite(ORIGINAL, near, CFG))


def test_length_ratio_and_short_text_exemption():
    long_ = GOOD.replace("Could you forward", "Could you please, whenever convenient, " * 12 + "forward")
    assert any("length ratio" in p for p in pp.check_rewrite(ORIGINAL, long_, CFG))
    short = "Thanks.\n\nElmar\n\n" + DISCLAIMER
    assert pp.check_rewrite(short, short, CFG) == []  # under min_chars_for_similarity: exempt
