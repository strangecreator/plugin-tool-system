import json

import pytest

from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("(125 * 8) / 4", 250),
        ("-2 ** 2", -4),
        ("(+3 + 2) * 4 - 1", 19),
        ("7 // 2", 3),
        ("7 % 2", 1),
        ("2 ** -3", 0.125),
        ("1.5 + 2.25", 3.75),
    ],
)
def test_arithmetic(registry: Registry, context: ToolContext, expression: str, expected: float) -> None:
    result = registry.execute("calculator", json.dumps({"expression": expression}), context)
    assert result["ok"]
    assert result["data"]["value"] == expected


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('id')",
        "open('/etc/passwd').read()",
        "(1).__class__",
        "[1, 2]",
        "True",
        "'hello'",
        "1 << 2",
        "1 +",
        " ",
        "1 / 0",
        "10 ** 101",
        "1e101",
        "1e309",
        "(-1) ** 0.5",
        "9" * 400,
        "1+" * 70 + "1",
        "-" * 40 + "1",
    ],
)
def test_rejects_unsafe_or_unbounded_expressions(registry: Registry, context: ToolContext, expression: str) -> None:
    result = registry.execute("calculator", json.dumps({"expression": expression}), context)
    assert result["ok"] is False
    assert result["error"]["code"] in {"invalid_expression", "arithmetic_limit", "arithmetic_error"}
