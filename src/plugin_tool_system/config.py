"""Environment-based configuration shared by the CLI and web UI."""

from typing import Any
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from plugin_tool_system.errors import AppError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_base_url: str = ""
    openai_model: str = ""
    openai_api_key: SecretStr = SecretStr("")
    openai_extra_body: dict[str, Any] = Field(default_factory=dict)
    database_path: Path | None = None
    max_rounds: int = Field(default=8, ge=1, le=32)
    max_tool_calls: int = Field(default=16, ge=1, le=64)
    http_timeout: float = Field(default=30.0, ge=0.1, le=120)
    http_retries: int = Field(default=2, ge=0, le=3)
    max_tokens: int = Field(default=1500, ge=64, le=8192)
    enable_plugins: bool = True
    log_level: str = "INFO"
    weather_geocoding_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    weather_forecast_url: str = "https://api.open-meteo.com/v1/forecast"
    currency_url: str = "https://api.frankfurter.dev/v1/latest"
    wikipedia_url: str = "https://en.wikipedia.org/w/api.php"

    @field_validator("openai_base_url", "weather_geocoding_url", "weather_forecast_url", "currency_url", "wikipedia_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if value == "":
            return value

        parsed = urlsplit(value)
        if parsed.port is not None and parsed.port == 0:
            raise ValueError("Use a port between 1 and 65535.")

        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Use an HTTP(S) URL with a host and without credentials, query parameters, or a fragment.")

        return value.rstrip("/")

    @field_validator("database_path", mode="before")
    @classmethod
    def normalize_database_path(cls, value: Any) -> Any:
        return None if value == "" else value

    @field_validator("log_level")
    @classmethod
    def validate_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Choose DEBUG, INFO, WARNING, ERROR, or CRITICAL.")

        return level

    def require_model(self) -> None:
        if not self.openai_base_url or not self.openai_model.strip():
            raise AppError("configuration", "Set OPENAI_BASE_URL and OPENAI_MODEL, or use --offline for the scripted demo.")

        if self.openai_extra_body.keys() & {"model", "messages", "tools", "tool_choice", "max_tokens", "stream"}:
            raise AppError("configuration", "OPENAI_EXTRA_BODY may only contain additional provider-specific options.")
