"""Runtime configuration. Production settings fail closed."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://caw:caw@localhost:5432/caw"
    secret_key: str = INSECURE_SECRET
    public_base_url: str = "http://localhost:8080"

    # Owner bootstrap (development convenience; production uses the CLI).
    owner_email: str | None = None
    owner_password: str | None = None

    # Mail transport
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_security: Literal["none", "starttls", "tls"] = "none"
    smtp_timeout_seconds: float = 20.0
    mail_daily_limit: int = 10
    # Recipient-local weekday window, e.g. "08:00-18:30". Empty disables the window.
    send_window: str = "08:00-18:30"
    send_window_weekdays_only: bool = True

    # Development fault injection: comma separated recipient addresses whose
    # submission is aborted after DATA was transmitted (delivery uncertain).
    dev_fault_uncertain_recipients: str = ""

    # Limits
    import_max_bytes: int = 5 * 1024 * 1024
    import_max_rows: int = 20000
    page_size_max: int = 200
    session_hours: int = 12
    login_max_failures: int = 5

    @field_validator("public_base_url")
    @classmethod
    def strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def fault_uncertain(self) -> set[str]:
        if self.is_production:
            return set()
        return {a.strip().lower() for a in self.dev_fault_uncertain_recipients.split(",") if a.strip()}

    def production_problems(self) -> list[str]:
        """Configuration problems that must stop a production boot."""
        problems: list[str] = []
        if not self.is_production:
            return problems
        if self.secret_key == INSECURE_SECRET or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a unique value of at least 32 characters.")
        if not self.public_base_url.startswith("https://"):
            problems.append("PUBLIC_BASE_URL must use https:// in production.")
        if self.owner_password:
            problems.append("OWNER_PASSWORD must not be set in production; create the owner with the CLI.")
        if self.dev_fault_uncertain_recipients:
            problems.append("DEV_FAULT_UNCERTAIN_RECIPIENTS is a development-only setting.")
        return problems

    def production_mail_problems(self) -> list[str]:
        """Missing requirements for live production mail (sending stays blocked until empty)."""
        problems: list[str] = []
        if self.smtp_security == "none":
            problems.append("SMTP_SECURITY must be starttls or tls with certificate verification.")
        if not self.smtp_username or not self.smtp_password:
            problems.append("SMTP credentials are not configured.")
        if not self.public_base_url.startswith("https://"):
            problems.append("A public HTTPS unsubscribe endpoint (PUBLIC_BASE_URL) is required.")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
