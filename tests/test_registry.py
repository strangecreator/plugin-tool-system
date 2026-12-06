import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from plugin_tool_system.errors import AppError
from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext, FunctionTool
from plugin_tool_system.tools.calculator import CalculatorArguments, calculator_tool


def test_schemas(registry: Registry) -> None:
    schemas = registry.schemas()
    assert {schema["function"]["name"] for schema in schemas} == {"calculator", "weather", "currency", "wikipedia", "sql_query"}
    assert all(schema["function"]["parameters"]["additionalProperties"] is False for schema in schemas)


def test_duplicate_registration(registry: Registry) -> None:
    with pytest.raises(AppError, match="already registered"):
        registry.register(calculator_tool())


@pytest.mark.parametrize(("name", "description"), [("bad name", "desc"), ("x" * 65, "desc"), ("valid", " ")])
def test_invalid_contract(name: str, description: str) -> None:
    with pytest.raises(AppError):
        Registry().register(FunctionTool(name, description, CalculatorArguments, lambda args, ctx: {}))


@pytest.mark.parametrize("raw", ["{", "[]", '{"expression":12}', '{"expression":"1", "extra":true}', "x" * 16_001])
def test_invalid_arguments(registry: Registry, context: ToolContext, raw: str) -> None:
    assert registry.execute("calculator", raw, context)["error"]["code"] == "invalid_arguments"


def test_unknown_tool(registry: Registry, context: ToolContext) -> None:
    assert registry.execute("missing", "{}", context)["error"]["code"] == "unknown_tool"


@pytest.mark.parametrize(
    ("handler", "code"),
    [
        (Mock(side_effect=RuntimeError("SECRET")), "tool_exception"),
        (lambda args, ctx: {"large": "x" * 32_000}, "tool_output_too_large"),
        (lambda args, ctx: [1], "invalid_tool_output"),
        (lambda args, ctx: {"bad": float("nan")}, "tool_exception"),
    ],
)
def test_plugin_failures_are_contained(context: ToolContext, handler: object, code: str) -> None:
    registry = Registry()
    registry.register(FunctionTool("test", "Test tool.", CalculatorArguments, handler))
    result = registry.execute("test", '{"expression":"1"}', context)
    assert result["error"]["code"] == code
    assert "SECRET" not in json.dumps(result)


def test_entry_point_loading(monkeypatch: pytest.MonkeyPatch, context: ToolContext) -> None:
    factory = Mock(return_value=[calculator_tool()])
    entries = Mock(return_value=[SimpleNamespace(name="external", load=Mock(return_value=factory))])
    monkeypatch.setattr("plugin_tool_system.registry.entry_points", entries)
    registry = Registry()
    registry.load_plugins()
    entries.assert_called_once_with(group="plugin_tool_system.tools")
    assert registry.execute("calculator", '{"expression":"6*7"}', context)["data"]["value"] == 42


@pytest.mark.parametrize("factory", [Mock(side_effect=ImportError("SECRET")), Mock(return_value=[calculator_tool(), calculator_tool()])])
def test_broken_plugins_fail_startup(monkeypatch: pytest.MonkeyPatch, factory: Mock) -> None:
    monkeypatch.setattr("plugin_tool_system.registry.entry_points", lambda **kwargs: [SimpleNamespace(name="broken", load=lambda: factory)])
    with pytest.raises(AppError) as caught:
        Registry().load_plugins()

    assert "SECRET" not in str(caught.value)
