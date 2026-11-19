import os

# Tests use SQLite unless TEST_DATABASE_URL is set. Set before the app imports settings.
os.environ["APP_ENV"] = "local"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_poc.db")
