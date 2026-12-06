import json
import logging

import pytest
from pydantic import ValidationError

from plugin_tool_system.config import Settings
from plugin_tool_system.errors import AppError
from plugin_tool_system.logging import JSONFormatter, configure_logging


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/data",
        "https://user:password@example.org",
        "https://example.org?q=secret",
        "https://example.org#fragment",
        "http://",
        "http://localhost:bad",
        "http://localhost:0",
        "http://localhost:65536",
    ],
)
def test_invalid_urls(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openai_base_url=url)


@pytest.mark.parametrize(("field", "value"), [("max_rounds", 0), ("max_tool_calls", 100), ("http_timeout", 0), ("http_retries", -1), ("log_level", "verbose")])
def test_invalid_limits(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_environment_and_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:11434/v1/")
    monkeypatch.setenv("OPENAI_MODEL", "local-model")
    monkeypatch.setenv("OPENAI_API_KEY", "sensitive-key")
    settings = Settings(_env_file=None)
    settings.require_model()
    assert settings.openai_base_url == "http://localhost:11434/v1"
    assert "sensitive-key" not in repr(settings)


def test_missing_model_and_reserved_options(settings: Settings) -> None:
    with pytest.raises(AppError):
        Settings(_env_file=None).require_model()

    settings.openai_extra_body = {"messages": []}
    with pytest.raises(AppError):
        settings.require_model()


def test_empty_database_path_uses_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", "")
    assert Settings(_env_file=None).database_path is None


def test_json_logging(capsys: pytest.CaptureFixture) -> None:
    old_handlers = logging.getLogger().handlers[:]
    old_level = logging.getLogger().level
    try:
        configure_logging("INFO")
        logging.getLogger("test").info("tool_completed", extra={"fields": {"tool": "calculator", "status": "completed"}})
        output = capsys.readouterr()
        data = json.loads(output.err)
        assert data["event"] == "tool_completed" and data["tool"] == "calculator"
        assert output.out == ""
        record = logging.LogRecord("test", logging.WARNING, "", 0, "plain event", (), None)
        assert json.loads(JSONFormatter().format(record))["event"] == "plain event"
    finally:
        logging.getLogger().handlers = old_handlers
        logging.getLogger().setLevel(old_level)
