import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import models  # noqa: F401  (register models before create_all)
from app.api import api_router
from app.config import settings
from app.db import Base, add_missing_columns, describe_database, engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    add_missing_columns()
    logging.getLogger("uvicorn.error").info("Database: %s", describe_database())
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.middleware("http")
async def errors_as_json(request: Request, call_next):
    """Turn an unexpected server error into a JSON 500 *inside* the CORS layer. Otherwise the browser gets
    a 500 with no CORS headers and the web app can only say "cannot reach the API", hiding the real error."""
    try:
        return await call_next(request)
    except Exception as exc:  # noqa: BLE001 - logged, then reported to the caller
        logging.getLogger("uvicorn.error").exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"Server error: {type(exc).__name__}: {exc}"})


# Added after the error middleware so CORS wraps it: every response, errors included, gets CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(api_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}
