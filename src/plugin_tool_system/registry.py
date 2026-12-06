"""Tool discovery, schema validation and a consistent result envelope."""

import re
import json
import logging
from typing import Any
from importlib.metadata import entry_points

from pydantic import BaseModel, ValidationError

from plugin_tool_system.errors import AppError
from plugin_tool_system.contracts import Tool, ToolContext

logger = logging.getLogger(__name__)
ENTRY_POINT_GROUP = "plugin_tool_system.tools"
MAX_TOOL_OUTPUT = 32_000


class Registry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}", tool.name):
            raise AppError("plugin_contract", "Tool names must contain 1–64 letters, digits, underscores or hyphens and start with a letter or underscore.")

        if tool.name in self._tools:
            raise AppError("duplicate_tool", f"The tool name '{tool.name}' is already registered.")

        if not tool.description.strip() or not issubclass(tool.arguments_model, BaseModel) or not callable(tool.execute):
            raise AppError("plugin_contract", f"Tool '{tool.name}' must provide a description, a Pydantic arguments model and execute().")

        self._tools[tool.name] = tool

    def load_plugins(self) -> None:
        for entry in sorted(entry_points(group=ENTRY_POINT_GROUP), key=lambda item: item.name):
            try:
                factory = entry.load()
                for tool in factory():
                    self.register(tool)
            except AppError:
                raise
            except Exception as exc:
                raise AppError("plugin_load", f"Plugin '{entry.name}' failed to load. Check its factory and installed dependencies.") from exc

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {"type": "function", "function": {"name": tool.name, "description": tool.description, "parameters": tool.arguments_model.model_json_schema()}}
            for tool in self._tools.values()
        ]

    def execute(self, name: str, raw_arguments: str, context: ToolContext) -> dict[str, Any]:
        tool = self._tools.get(name)
        if tool is None:
            return {"ok": False, "error": {"code": "unknown_tool", "message": f"Choose one of: {', '.join(self._tools)}."}}

        if len(raw_arguments) > 16_000:
            return {"ok": False, "error": {"code": "invalid_arguments", "message": "Tool arguments exceed 16,000 characters."}}

        try:
            arguments = tool.arguments_model.model_validate_json(raw_arguments)
        except ValidationError as exc:
            details = [{"field": ".".join(map(str, item["loc"])), "message": item["msg"]} for item in exc.errors(include_input=False, include_url=False)]
            return {"ok": False, "error": {"code": "invalid_arguments", "message": "Arguments must match the tool schema.", "details": details}}

        try:
            output = tool.execute(arguments.model_dump(), context)
            if not isinstance(output, dict):
                raise AppError("invalid_tool_output", "The tool must return a JSON object.")

            serialized = json.dumps(output, allow_nan=False, ensure_ascii=False)
            if len(serialized) > MAX_TOOL_OUTPUT:
                raise AppError("tool_output_too_large", "The tool output exceeds 32,000 characters. Narrow the request.")

            return {"ok": True, "data": output}
        except AppError as exc:
            return {"ok": False, "error": exc.as_dict()}
        except Exception:
            logger.error("tool_exception", extra={"fields": {"tool": name}})
            return {"ok": False, "error": {"code": "tool_exception", "message": "The tool failed internally. Try a different request."}}
