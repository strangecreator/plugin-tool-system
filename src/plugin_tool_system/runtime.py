"""Own client and fixture-server lifetimes outside the application core."""

from contextlib import ExitStack, contextmanager
from collections.abc import Iterator

import httpx

from plugin_tool_system.http import JSONHTTP
from plugin_tool_system.agent import Agent
from plugin_tool_system.model import ModelClient
from plugin_tool_system.tools import build_registry
from plugin_tool_system.config import Settings
from plugin_tool_system.offline import offline_settings
from plugin_tool_system.contracts import ToolContext


@contextmanager
def agent_runtime(settings: Settings, *, offline: bool = False) -> Iterator[Agent]:
    with ExitStack() as stack:
        if offline:
            settings = stack.enter_context(offline_settings(settings))

        client = stack.enter_context(
            httpx.Client(
                timeout=settings.http_timeout,
                follow_redirects=False,
                headers={
                    "User-Agent": "PluginToolSystem/0.1 (https://github.com/strangecreator/plugin-tool-system)",
                },
            )
        )
        http = JSONHTTP(client, settings.http_retries)
        yield Agent(ModelClient(settings, http), build_registry(plugins=settings.enable_plugins), ToolContext(settings, http))
