"""Configuration loaded from environment variables (.env)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"

    public_base_url: str = "http://127.0.0.1:8000"
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    max_pages: int = Field(default=15, ge=1, le=30)
    crawl_timeout_seconds: float = Field(default=12.0, gt=0)
    user_agent: str = "AgenticStackPitchBot/1.0"
    enable_screenshots: bool = False

    google_service_account_json: str = "credentials/service_account.json"
    google_sheet_id: str = ""
    tracking_sheet_name: str = "Pitches"

    db_path: str = "data/pitches.db"
    screenshot_dir: str = "static/screenshots"

    def resolve_path(self, raw: str) -> Path:
        p = Path(raw)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def db_file(self) -> Path:
        return self.resolve_path(self.db_path)

    @property
    def screenshots_path(self) -> Path:
        return self.resolve_path(self.screenshot_dir)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
