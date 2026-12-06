"""Public plugin contract. Plugins depend on this module, rather than the agent."""

from typing import Any, Protocol
from dataclasses import dataclass
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict

from plugin_tool_system.http import JSONHTTP
from plugin_tool_system.config import Settings


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


@dataclass(frozen=True)
class ToolContext:
    settings: Settings
    http: JSONHTTP


class Tool(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str: ...

    @property
    def arguments_model(self) -> type[BaseModel]: ...

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]: ...


@dataclass(frozen=True)
class FunctionTool:
    name: str
    description: str
    arguments_model: type[BaseModel]
    handler: Callable[[dict[str, Any], ToolContext], dict[str, Any]]

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        return self.handler(arguments, context)
