"""Built-in tools use the same contract as installed plugins."""

from plugin_tool_system.registry import Registry
from plugin_tool_system.tools.web import web_tools
from plugin_tool_system.tools.database import sql_tool
from plugin_tool_system.tools.calculator import calculator_tool


def build_registry(*, plugins: bool = True) -> Registry:
    registry = Registry()
    for tool in [calculator_tool(), *web_tools(), sql_tool()]:
        registry.register(tool)

    if plugins:
        registry.load_plugins()

    return registry
