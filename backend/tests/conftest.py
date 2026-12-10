import os

# Tests use SQLite unless TEST_DATABASE_URL is set. Set before the app imports settings.
# Parallel runs: give each runner its own file, e.g. TEST_DATABASE_URL=sqlite:////tmp/poc_<name>.db
os.environ["APP_ENV"] = "local"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_poc.db")

import pytest  # noqa: E402

from app import models  # noqa: E402,F401
from app.db import Base, SessionLocal, engine  # noqa: E402


@pytest.fixture()
def db():
    """A fresh schema and session for one test."""
    from app.engine.dashboard import clear_dashboard_cache

    clear_dashboard_cache()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        clear_dashboard_cache()
