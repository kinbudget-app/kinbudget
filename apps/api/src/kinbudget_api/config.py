"""Settings, read from KINBUDGET_* environment variables or apps/api/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KINBUDGET_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kinbudget:kinbudget@localhost:5433/kinbudget"
    data_dir: Path = Path("../../data")
    web_dir: Path | None = None  # built web app, served by the API in production

    cookie_secure: bool = True
    session_days: int = 30

    max_upload_mb: int = 20

    # Statements arrive by uploading a file in the app unless this is on. When on, the app also
    # checks the household mailbox through gmail-service every few hours.
    use_gmail_import: bool = False
    gmail_service_url: str | None = None
    gmail_service_key: str | None = None
    statement_sender_domain: str = "atlantico.eu"
    # The feed rule (module) whose documents are bank statements. Other types are not read here.
    statement_feed_type: str = "atlantico"
    # Domains whose DKIM signature proves the bank sent it. The bank signs with its own
    # Microsoft 365 tenant name rather than atlantico.eu. Comma separated.
    statement_signing_domains: str = "atlantico.eu,bancoatlantico.onmicrosoft.com"
    sync_interval_hours: float = 4


@lru_cache
def get_settings() -> Settings:
    return Settings()
