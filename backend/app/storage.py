"""File storage behind a tiny protocol (local disk now, S3 later)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Protocol

DEFAULT_ROOT = "runtime/uploads"


class Storage(Protocol):
    def save(self, name: str, data: bytes) -> str: ...
    def read(self, ref: str) -> bytes: ...


class LocalStorage:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def _resolve(self, ref: str) -> Path:
        path = (self.root / ref).resolve()
        if path != self.root and self.root not in path.parents:
            raise ValueError(f"path escapes storage root: {ref!r}")
        return path

    def save(self, name: str, data: bytes) -> str:
        """Store bytes under a sanitised base name; returns the ref to pass to `read`."""
        base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name.replace("\\", "/")).name).lstrip(".") or "file"
        path = self._resolve(base)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return base

    def read(self, ref: str) -> bytes:
        return self._resolve(ref).read_bytes()


def get_storage() -> LocalStorage:
    return LocalStorage(os.environ.get("UPLOADS_DIR", DEFAULT_ROOT))
