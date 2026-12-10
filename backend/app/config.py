import logging
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Repo root .env, whatever the current working directory is.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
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
    llm_mode: str = "auto"  # auto | openai | offline | stub
    outbox_dir: str = "runtime/outbox"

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
