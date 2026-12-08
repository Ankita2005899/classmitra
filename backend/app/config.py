"""Reads settings from environment variables (and from backend/.env while developing).

Secrets such as API keys live ONLY here, on the server. They are never put in
HTML or JavaScript, because anyone can read those files in the browser.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Always resolve backend/.env regardless of working directory.
    model_config = SettingsConfigDict(env_file=str(Path(__file__).resolve().parents[1] / ".env"), extra="ignore")

    app_env: str = "development"
    # Websites allowed to call this API from a browser (comma separated).
    allowed_origins: str = (
        "http://localhost:5500,http://127.0.0.1:5500,https://ankita2005899.github.io"
    )
    gemini_api_key: str = ""  # free key from Google AI Studio (used from Phase 2)
    # Database. MySQL: mysql+pymysql://root:PASSWORD@localhost:3306/classmitra
    # If empty, a local SQLite file is used so the app still starts.
    database_url: str = "sqlite:///./classmitra.db"
    jwt_secret: str = ""  # long random text that signs login tokens
    # Firebase project id (public, not a secret). Needed for Google and GitHub login.
    firebase_project_id: str = ""
    gemini_model: str = "gemini-2.5-flash"  # model that writes the lesson explanation
    gemini_fallback_models: str = "gemini-2.5-flash,gemini-2.0-flash"
    cf_account_id: str = ""
    cf_api_token: str = ""
    pexels_api_key: str = ""
    pixabay_api_key: str = ""
    pollinations_api_key: str = ""
    max_upload_mb: int = 100  # allows lecture videos/PPTs/board packs up to 100 MB

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()