"""Shared API plumbing: the db dependency and the service-error to HTTP mapping."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from fastapi import Depends, HTTPException

from app import services
from app.db import get_db

DB = Depends(get_db)
__all__ = ["DB", "get_db", "handle"]


def handle(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Map NotFound -> 404 and InvalidTransition -> 409 for a route function."""

    @wraps(fn)
    def inner(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except services.NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except services.InvalidTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    return inner
