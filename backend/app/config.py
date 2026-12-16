import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import URL


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_user: str = "nexus_app"
    db_password: SecretStr
    origin: str = "http://127.0.0.1:5173"
    frontend_dist: Path | None = None
    vault_url: str | None = None
    vault_ca: Path | None = None
    vault_identity: Path | None = None
    vault_mode: Literal["disabled", "synthetic", "production"] = "disabled"
    import_upload_mib: int = Field(default=12, ge=1, le=25)

    @field_validator("db_password")
    @classmethod
    def require_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value():
            raise ValueError("A database password is required")
        return value

    @field_validator("origin")
    @classmethod
    def validate_origin(cls, value: str) -> str:
        origin = urlsplit(value)
        port = origin.port
        if (
            not origin.hostname
            or origin.scheme not in {"http", "https"}
            or any(character.isspace() for character in value)
            or "\\" in value
            or origin.username is not None
            or origin.password is not None
            or origin.path
            or origin.query
            or origin.fragment
            or value != f"{origin.scheme}://{origin.netloc}"
            or port == 0
        ):
            raise ValueError("Expected an HTTP(S) origin with no path")
        if origin.scheme == "http" and origin.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValueError("HTTPS is required for non-local origins")
        return value

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database="nexus",
        )


def load_settings() -> Settings:
    values = {
        field: os.environ[env_name]
        for field in Settings.model_fields
        if (env_name := f"NEXUS_{field.upper()}") in os.environ
    }
    return Settings.model_validate(values)
