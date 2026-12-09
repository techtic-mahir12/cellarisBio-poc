from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import models  # noqa: F401  (register models before create_all)
from app.api_reviews import router as reviews_router
from app.config import settings
from app.db import Base, engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+" if settings.app_env == "local" else None,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(reviews_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}


@app.get("/api/test-data.zip")
def test_data() -> FileResponse:
    """Synthetic test packages (with a README of expected findings) for users to try the tool."""
    if not settings.test_data_zip.is_file():
        raise HTTPException(404, "Test data not available: run `make data` and `make test-zip` on the server")
    return FileResponse(settings.test_data_zip, media_type="application/zip", filename="ppap_test_data.zip")
