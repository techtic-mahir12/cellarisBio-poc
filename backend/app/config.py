from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "POC Starter"
    database_url: str = "sqlite:///./poc.db"
    cors_origins: list[str] = ["http://localhost:5173"]
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"


settings = Settings()
