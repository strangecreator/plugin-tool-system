"""Bounded arithmetic evaluation through Python's syntax tree."""

import ast
import math
import operator
from typing import Any
from collections.abc import Callable

from pydantic import Field

from plugin_tool_system.errors import ToolError
from plugin_tool_system.contracts import Arguments, ToolContext, FunctionTool

OPERATORS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


class CalculatorArguments(Arguments):
    expression: str = Field(min_length=1, max_length=500, description="Arithmetic using numbers, parentheses and + - * / // % **.")


def _bounded(value: Any) -> int | float:
    if type(value) not in {int, float} or not math.isfinite(value) or abs(value) > 1e100:
        raise ToolError("arithmetic_limit", "Use finite real numbers with absolute values at most 1e100.")

    return value  # type: ignore[no-any-return]


def _evaluate(node: ast.AST, depth: int = 0) -> int | float:
    if depth > 32:
        raise ToolError("arithmetic_limit", "The expression exceeds 32 levels of nesting.")

    if isinstance(node, ast.Constant):
        return _bounded(node.value)

    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand, depth + 1)
        return value if isinstance(node.op, ast.UAdd) else -value

    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _evaluate(node.left, depth + 1), _evaluate(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ToolError("arithmetic_limit", "Use exponents with an absolute value at most 100.")

        return _bounded(OPERATORS[type(node.op)](left, right))

    raise ToolError("invalid_expression", "Use numeric arithmetic. Names, calls, attributes and collections are outside the calculator grammar.")


def calculate(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    expression = str(arguments["expression"]).strip()
    try:
        tree = ast.parse(expression, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 128:
            raise ToolError("arithmetic_limit", "The expression exceeds 128 syntax nodes.")

        return {"expression": expression, "value": _evaluate(tree.body)}
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ToolError("invalid_expression", "The arithmetic expression is malformed.") from exc
    except (ZeroDivisionError, OverflowError) as exc:
        raise ToolError("arithmetic_error", "The expression divides by zero or exceeds the supported numeric range.") from exc


def calculator_tool() -> FunctionTool:
    return FunctionTool("calculator", "Evaluate numeric arithmetic accurately. Supports + - * / // % ** and parentheses.", CalculatorArguments, calculate)
