import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Repo root .env, whatever the current working directory is.
ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"
CONFIG_DIR = ROOT_DIR / "config"
SQLITE_FALLBACK_URL = "sqlite:///./poc.db"


class Settings(BaseSettings):
    # Precedence: real environment variables > .env > defaults.
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    app_name: str = "POC Starter"
    app_env: Literal["local", "staging", "production"] = "local"
    database_url: str = ""
    cors_origins: list[str] = ["http://localhost:5173"]
    openai_api_key: str = ""
    llm_model: str = "gpt-4o"
    use_llm: bool = True  # LLM steps run only if this is true AND OPENAI_API_KEY is set
    upload_dir: Path = ROOT_DIR / "data" / "uploads"
    max_upload_mb: int = 25
    # .json = manually verified drawing specification (doc §3 Module 3: allowed stand-in for a drawing)
    allowed_extensions: list[str] = [".pdf", ".xlsx", ".xls", ".docx", ".json"]
    # Temporary storage (doc §5): delete a review's uploaded files once processing has finished.
    # Findings, evidence and the report come from the database, so they stay available.
    delete_uploads_after_review: bool = True
    # Synthetic test packages offered for download on the Upload screen (built by `make test-zip`)
    test_data_zip: Path = ROOT_DIR / "data" / "test_data.zip"

    @model_validator(mode="after")
    def _check_database_url(self) -> "Settings":
        if self.app_env == "local":
            if not self.database_url:
                logger.warning(
                    "Running on SQLite. Set DATABASE_URL in .env to use your local Postgres, "
                    "then run make db-create."
                )
                self.database_url = SQLITE_FALLBACK_URL
        elif not self.database_url or self.database_url.startswith("sqlite"):
            raise ValueError(
                f"APP_ENV={self.app_env} requires DATABASE_URL to be set to a non-SQLite database."
            )
        return self


settings = Settings()


@lru_cache
def load_yaml(name: str) -> dict[str, Any]:
    """Load config/<name>.yaml (thresholds, synonyms, prompts live there, not in code)."""
    return yaml.safe_load((CONFIG_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
