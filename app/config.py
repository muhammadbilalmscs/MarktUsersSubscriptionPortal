"""Application configuration, read from environment variables (and an optional .env file)."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # "development" or "production". Production enforces a SECRET_KEY and hides the API docs.
    app_env: str = "development"

    # Signs the admin session cookie. Generate with:
    #   python -c "import secrets; print(secrets.token_urlsafe(48))"
    secret_key: str = ""

    # SQLite file (local / Docker volume) or a Postgres URL such as the one Neon gives you.
    database_url: str = "sqlite:///./data/masala_markt.db"

    # Public address of the site, used for the QR code (QR points to <PUBLIC_BASE_URL>/register).
    public_base_url: str = "http://localhost:8000"

    # Where the "Back to Masala Markt" button on the success page leads.
    store_website_url: str = "/register"

    # Send the session cookie only over HTTPS. Must be true in production behind HTTPS.
    session_cookie_secure: bool = False
    session_max_age_seconds: int = 8 * 60 * 60

    # Public registration: max attempts per IP address per window.
    register_rate_limit: int = 10
    register_rate_window_seconds: int = 600

    # Admin login: max failed attempts per IP address per window.
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 900

    # Optional one-time bootstrap: if no admin exists yet and both are set, an admin is created
    # on startup. Remove ADMIN_PASSWORD from the environment after the first start.
    admin_username: str | None = None
    admin_password: str | None = None

    # Region used for phone numbers entered without a country code (e.g. 0151 ...).
    default_phone_region: str = "DE"

    @field_validator("public_base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("PUBLIC_BASE_URL must start with http:// or https://")
        return value

    @field_validator("database_url")
    @classmethod
    def _normalise_db_url(cls, value: str) -> str:
        # Neon/Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver name.
        value = value.strip()
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def registration_url(self) -> str:
        return f"{self.public_base_url}/register"


@lru_cache
def get_settings() -> Settings:
    return Settings()
