import json
from unittest.mock import Mock

import httpx
import respx
import pytest
from conftest import completion

from plugin_tool_system.model import ModelClient
from plugin_tool_system.errors import AppError
from plugin_tool_system.contracts import ToolContext


def test_wire_payload_and_auth(context: ToolContext, respx_mock: respx.MockRouter) -> None:
    context.settings.openai_extra_body = {"thinking": {"type": "disabled"}}
    route = respx_mock.post("https://model.example/v1/chat/completions").respond(json=completion("hello"))
    message, usage = ModelClient(context.settings, context.http).complete([{"role": "user", "content": "Hi"}], [])
    body = json.loads(route.calls[0].request.content)
    assert body["model"] == "test-model"
    assert body["thinking"] == {"type": "disabled"}
    assert route.calls[0].request.headers["authorization"] == "Bearer secret-test-key"
    assert message.wire() == {"role": "assistant", "content": "hello"}
    assert usage["completion_tokens"] == 5


def test_null_calls_and_reasoning_round_trip(context: ToolContext, respx_mock: respx.MockRouter) -> None:
    payload = {"choices": [{"message": {"role": "assistant", "content": "answer", "tool_calls": None, "reasoning_content": "reasoning"}}]}
    respx_mock.post("https://model.example/v1/chat/completions").respond(json=payload)
    message, _ = ModelClient(context.settings, context.http).complete([], [])
    assert message.tool_calls == []
    assert message.wire()["reasoning_content"] == "reasoning"


@pytest.mark.parametrize(
    "payload",
    [{}, {"choices": []}, completion(), completion("", finish="length"), completion("", finish="content_filter"), {"choices": [{"message": {"role": "user", "content": "wrong"}}]}],
)
def test_malformed_model_responses(context: ToolContext, respx_mock: respx.MockRouter, payload: dict) -> None:
    respx_mock.post("https://model.example/v1/chat/completions").respond(json=payload)
    with pytest.raises(AppError):
        ModelClient(context.settings, context.http).complete([], [])


@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500, 301])
def test_http_errors_are_sanitized(context: ToolContext, respx_mock: respx.MockRouter, status: int) -> None:
    respx_mock.get("https://example.test/data").respond(status, text="SECRET")
    with pytest.raises(AppError) as caught:
        context.http.request("GET", "https://example.test/data")

    assert caught.value.code == "http_status"
    assert "SECRET" not in str(caught.value)


@pytest.mark.parametrize("body", [b"invalid json", b"\xff", b"x" * 2_000_001])
def test_invalid_or_large_body(context: ToolContext, respx_mock: respx.MockRouter, body: bytes) -> None:
    respx_mock.get("https://example.test/data").respond(content=body)
    with pytest.raises(AppError):
        context.http.request("GET", "https://example.test/data")


@pytest.mark.parametrize("first", [httpx.Response(429), httpx.Response(503), httpx.ConnectError("SECRET")])
def test_bounded_retries(context: ToolContext, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch, first: object) -> None:
    context.http.retries = 2
    sleep = Mock()
    monkeypatch.setattr("plugin_tool_system.http.time.sleep", sleep)
    route = respx_mock.get("https://example.test/data").mock(side_effect=[first, httpx.Response(200, json={"ok": True})])
    assert context.http.request("GET", "https://example.test/data") == {"ok": True}
    assert route.call_count == 2
    sleep.assert_called_once_with(0.25)


def test_timeout_exhaustion(context: ToolContext, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    context.http.retries = 1
    monkeypatch.setattr("plugin_tool_system.http.time.sleep", lambda _: None)
    route = respx_mock.get("https://example.test/data").mock(side_effect=httpx.ReadTimeout("SECRET"))
    with pytest.raises(AppError) as caught:
        context.http.request("GET", "https://example.test/data")

    assert caught.value.code == "http_connection"
    assert route.call_count == 2
