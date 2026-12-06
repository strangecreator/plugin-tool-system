import json
from typing import Any
from collections.abc import Iterator

import httpx
import pytest
from pydantic import SecretStr

from plugin_tool_system.http import JSONHTTP
from plugin_tool_system.tools import build_registry
from plugin_tool_system.config import Settings
from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, request: pytest.FixtureRequest) -> None:
    if request.node.get_closest_marker("slow"):
        return

    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)

    monkeypatch.setenv("GRADIO_ANALYTICS_ENABLED", "False")
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None, openai_base_url="https://model.example/v1", openai_model="test-model", openai_api_key=SecretStr("secret-test-key"), http_retries=0, enable_plugins=False
    )


@pytest.fixture
def context(settings: Settings) -> Iterator[ToolContext]:
    with httpx.Client(timeout=1) as client:
        yield ToolContext(settings, JSONHTTP(client, retries=0))


@pytest.fixture
def registry() -> Registry:
    return build_registry(plugins=False)


def completion(content: str | None = None, calls: list[tuple[str, dict[str, Any] | str]] | None = None, *, prefix: str = "call", finish: str = "stop") -> dict[str, Any]:
    return {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": [
                        {"id": f"{prefix}_{index}", "type": "function", "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args)}}
                        for index, (name, args) in enumerate(calls or [])
                    ],
                },
                "finish_reason": finish,
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
