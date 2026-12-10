"""Build config/voices.yaml style cards from voice sample emails. DEV data only (never data/test).

    backend/.venv/bin/python scripts/build_voices.py [--data-dir data/dev] [--out config/voices.yaml]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engine.drafting import build_style_card

HEADER = "# Style cards for M6 drafting, built by scripts/build_voices.py from SYNTHETIC DEV voice samples.\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(ROOT / "data" / "dev"))
    ap.add_argument("--out", default=str(ROOT / "config" / "voices.yaml"))
    args = ap.parse_args()
    if Path(args.data_dir).name == "test":
        sys.exit("refusing to build voices from data/test (held out)")
    voices = {}
    for voice in ("elmar", "corporate"):
        samples = json.loads((Path(args.data_dir) / "voice" / f"{voice}_samples.json").read_text())["samples"]
        voices[voice] = build_style_card(samples)
    dumped = yaml.safe_dump({"voices": voices}, sort_keys=False, allow_unicode=True)
    Path(args.out).write_text(HEADER + dumped)
    print(f"wrote {args.out}: " + ", ".join(f"{k} ({v['n_samples']} samples)" for k, v in voices.items()))


if __name__ == "__main__":
    main()
