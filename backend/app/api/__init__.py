"""All routers under `/api` (one service layer behind them: `app.services`)."""

from fastapi import APIRouter

from app.api import actions, browse, ops

api_router = APIRouter(prefix="/api")
for _r in (actions.router, browse.router, ops.router):
    api_router.include_router(_r)
