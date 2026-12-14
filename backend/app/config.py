from pathlib import Path
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "BriefReady API"
    app_version: str = "1.0.0"
    environment: str = "development"  # development | production | test

    mongodb_uri: str = "mongodb://127.0.0.1:27017"
    mongodb_db_name: str = "briefready"

    jwt_secret_key: str = "briefready-dev-secret-key-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    cors_origin_regex: str = r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"

    ai_mode: str = "auto"  # auto | live | demo

    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _enforce_production_defaults(self) -> "Settings":
        if self.is_production:
            if "mongodb_uri" not in self.model_fields_set:
                self.mongodb_uri = ""
            if "cors_origin_regex" not in self.model_fields_set:
                self.cors_origin_regex = ""
        return self

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def cors_origin_list(self) -> List[str]:
        origins: List[str] = []
        for raw in self.cors_origins.split(","):
            cleaned = raw.strip().rstrip("/")
            if not cleaned:
                continue
            if self.is_production and cleaned == "*":
                continue
            origins.append(cleaned)
        return origins


settings = Settings()
