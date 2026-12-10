"""Mock outbox: one JSON object per line in `<OUTBOX_DIR>/<platform>.jsonl`, created lazily."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from app.clock import utcnow
from app.config import settings


def outbox_dir() -> Path:
    return Path(os.environ.get("OUTBOX_DIR") or settings.outbox_dir)


def write_line(platform: str, method: str, payload: dict[str, Any]) -> Path:
    path = outbox_dir() / f"{platform}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "timestamp": utcnow().isoformat(timespec="seconds"),
        "platform": platform,
        "method": method,
        "payload": payload,
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, default=str) + "\n")
    return path
