"""YAML config from the repo `config/` dir, deep-merged with TenantConfig rows (tenant overrides win)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
_cache: dict[str, dict] = {}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _load_yaml(name: str) -> dict:
    if name not in _cache:
        path = CONFIG_DIR / f"{name}.yaml"
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        _cache[name] = data or {}
    return _cache[name]


def get(name: str, db: Session | None = None) -> dict:
    """Return config `name`. With a db, TenantConfig rows for that name are merged on top (not cached)."""
    base = copy.deepcopy(_load_yaml(name))
    if db is None:
        return base
    from app.models import TenantConfig
    from app.tenancy import tq

    for row in db.scalars(tq(TenantConfig, TenantConfig.name == name).order_by(TenantConfig.id)).all():
        base = deep_merge(base, row.value_json or {})
    return base


def clear_cache() -> None:
    _cache.clear()
