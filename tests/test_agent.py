import json

import httpx
import respx
import pytest
from conftest import completion

from plugin_tool_system.agent import Agent
from plugin_tool_system.model import ModelClient
from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext


def agent(context: ToolContext, registry: Registry) -> Agent:
    return Agent(ModelClient(context.settings, context.http), registry, context)


def test_multiple_tool_calls_and_message_order(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post("https://model.example/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(200, json=completion(calls=[("calculator", {"expression": "6*7"}), ("sql_query", {"query": "SELECT COUNT(*) FROM products"})])),
            httpx.Response(200, json=completion("42 and 4")),
        ]
    )
    result = agent(context, registry).run("Calculate and query.")
    assert result.status == "completed" and result.answer == "42 and 4"
    assert result.model_requests == 2 and result.tool_calls == 2
    assert [event.kind for event in result.trace] == ["model", "tool", "tool", "model"]
    messages = json.loads(route.calls[1].request.content)["messages"]
    assert [message["role"] for message in messages] == ["system", "user", "assistant", "tool", "tool"]
    assert [message["tool_call_id"] for message in messages[-2:]] == ["call_0", "call_1"]
    assert json.loads(messages[-2]["content"])["data"]["value"] == 42


@pytest.mark.parametrize(
    ("name", "args", "code"), [("calculator", "{", "invalid_arguments"), ("missing", "{}", "unknown_tool"), ("calculator", {"expression": "1/0"}, "arithmetic_error")]
)
def test_model_can_recover_from_tool_errors(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter, name: str, args: dict | str, code: str) -> None:
    route = respx_mock.post("https://model.example/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(200, json=completion(calls=[(name, args)])),
            httpx.Response(200, json=completion(calls=[("calculator", {"expression": "2+2"})], prefix="retry")),
            httpx.Response(200, json=completion("4")),
        ]
    )
    result = agent(context, registry).run("Calculate.")
    assert result.status == "completed"
    assert result.trace[1].details["result"]["error"]["code"] == code
    assert result.trace[3].details["result"]["data"]["value"] == 4
    assert route.call_count == 3


def test_round_budget(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter) -> None:
    context.settings.max_rounds = 1
    respx_mock.post("https://model.example/v1/chat/completions").respond(json=completion(calls=[("calculator", {"expression": "1"})]))
    result = agent(context, registry).run("Loop")
    assert result.status == "limit_reached"
    assert result.model_requests == 1


def test_tool_budget_prevents_partial_batch(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter) -> None:
    context.settings.max_tool_calls = 1
    respx_mock.post("https://model.example/v1/chat/completions").respond(json=completion(calls=[("calculator", {"expression": "1"}), ("calculator", {"expression": "2"})]))
    result = agent(context, registry).run("Two calls")
    assert result.status == "limit_reached" and result.tool_calls == 0


@pytest.mark.parametrize("same_round", [True, False])
def test_duplicate_ids(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter, same_round: bool) -> None:
    response = completion(calls=[("calculator", {"expression": "1"})])
    if same_round:
        response["choices"][0]["message"]["tool_calls"] *= 2

    route = respx_mock.post("https://model.example/v1/chat/completions").respond(json=response)
    result = agent(context, registry).run("Loop")
    assert result.error["code"] == "duplicate_call_id"
    assert route.call_count == (1 if same_round else 2)


@pytest.mark.parametrize("prompt", ["", "  ", "x" * 16_001])
def test_invalid_prompt(context: ToolContext, registry: Registry, prompt: str) -> None:
    result = agent(context, registry).run(prompt)
    assert result.error["code"] == "invalid_prompt" and result.model_requests == 0


def test_model_failure_keeps_trace(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter) -> None:
    respx_mock.post("https://model.example/v1/chat/completions").respond(401)
    result = agent(context, registry).run("Hi")
    assert result.status == "failed" and result.error["code"] == "http_status"
    assert result.trace[-1].kind == "error"


def test_runs_have_isolated_history(context: ToolContext, registry: Registry, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post("https://model.example/v1/chat/completions").respond(json=completion("Hi"))
    shared = agent(context, registry)
    first, second = shared.run("one"), shared.run("two")
    assert first.run_id != second.run_id
    assert len(json.loads(route.calls[1].request.content)["messages"]) == 2
