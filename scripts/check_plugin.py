"""Verify discovery and execution after installing the separate example package."""

import json
import logging

import httpx

from plugin_tool_system.http import JSONHTTP
from plugin_tool_system.tools import build_registry
from plugin_tool_system.config import Settings
from plugin_tool_system.logging import configure_logging
from plugin_tool_system.contracts import ToolContext

configure_logging()

with httpx.Client() as client:
    registry = build_registry()
    context = ToolContext(Settings(_env_file=None), JSONHTTP(client))

    result = registry.execute("word_count", json.dumps({"text": "Plugins work through entry points"}), context)

    assert result == {"ok": True, "data": {"words": 5, "characters": 33}}, result

    logging.info("installed_plugin_verified", extra={"fields": {"plugin": "word_count"}})
