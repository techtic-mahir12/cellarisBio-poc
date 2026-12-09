import os
import sys
from pathlib import Path

# Tests use SQLite unless TEST_DATABASE_URL is set. Set before the app imports settings.
os.environ["APP_ENV"] = "local"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_poc.db")
os.environ["OPENAI_API_KEY"] = ""  # tests never call the real LLM

# The synthetic-data writers (scripts/ppapgen/render.py) are reused to build small test files.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import pytest  # noqa: E402
from ppapgen.render import write_doc  # noqa: E402


@pytest.fixture
def make_doc(tmp_path):
    """make_doc("name.xlsx", title, meta, header, rows, **kw) -> Path (format from the extension)."""

    def _make(name, title, meta, header, rows, **kw):
        path = tmp_path / name
        write_doc(path, path.suffix.lstrip("."), title, meta, header, rows, **kw)
        return path

    return _make
