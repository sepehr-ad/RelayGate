import os
from urllib.parse import quote_plus
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, case_sensitive=False)

    app_name: str = "RelayGate"
    environment: str = "production"
    database_url: str = ""
    database_host: str = "postgres"
    database_port: int = 5432
    database_name: str = "relaygate"
    database_user: str = "relaygate"
    database_password_file: str = "/run/secrets/database_password"
    master_key_file: str = "/run/secrets/master_key"
    session_secret_file: str = "/run/secrets/session_secret"
    initial_admin_password_file: str = "/run/secrets/initial_admin_password"
    initial_admin_username: str = "admin"
    public_base_url: str = "https://gateway.example.com"
    secure_cookies: bool = True
    session_minutes: int = 480
    request_timeout_seconds: float = 15.0
    trust_proxy_headers: bool = True
    request_log_retention_days: int = 90
    audit_log_retention_days: int = 365

    def read_secret_file(self, value: str) -> str:
        path = Path(value)
        if not path.is_file():
            raise RuntimeError(f"Required secret file is missing: {path}")
        secret = path.read_text(encoding="utf-8").strip()
        if not secret:
            raise RuntimeError(f"Required secret file is empty: {path}")
        return secret

    @property
    def master_key(self) -> str:
        return self.read_secret_file(self.master_key_file)

    @property
    def session_secret(self) -> str:
        return self.read_secret_file(self.session_secret_file)

    @property
    def initial_admin_password(self) -> str:
        return self.read_secret_file(self.initial_admin_password_file)

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        password = quote_plus(self.read_secret_file(self.database_password_file))
        return (
            f"postgresql+psycopg://{quote_plus(self.database_user)}:{password}"
            f"@{self.database_host}:{self.database_port}/{quote_plus(self.database_name)}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


def build_info() -> dict[str, str]:
    return {
        "version": os.getenv("APP_VERSION", "dev"),
        "commit": os.getenv("APP_COMMIT", "local"),
    }
