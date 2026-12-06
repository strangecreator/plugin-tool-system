"""Scripted HTTP fixtures for reproducible demos. This server performs no inference."""

import json
import logging
from typing import Any
from threading import Thread
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit
from collections.abc import Iterator

from pydantic import SecretStr

from plugin_tool_system.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Scenario:
    name: str
    prompt: str
    calls: list[tuple[str, dict[str, Any]]]


SCENARIOS = [
    Scenario("calculator", "Calculate (125 * 8) / 4.", [("calculator", {"expression": "(125 * 8) / 4"})]),
    Scenario("weather", "What is the current weather in Berlin?", [("weather", {"city": "Berlin"})]),
    Scenario("currency", "Convert 100 EUR to USD using the latest available rate.", [("currency", {"amount": 100, "base": "EUR", "target": "USD"})]),
    Scenario("sql", "Use SQL to find the total inventory value in the products table.", [("sql_query", {"query": "SELECT SUM(price * stock) AS inventory_value FROM products"})]),
    Scenario("wikipedia", "Search Wikipedia for Ada Lovelace and give a source link.", [("wikipedia", {"query": "Ada Lovelace", "limit": 1})]),
    Scenario("multiple", "Calculate 19 * 23 and convert 50 EUR to USD.", [("calculator", {"expression": "19 * 23"}), ("currency", {"amount": 50, "base": "EUR", "target": "USD"})]),
]


def _completion(payload: dict[str, Any]) -> dict[str, Any]:
    messages = payload.get("messages", [])
    prompt = next((message.get("content", "") for message in messages if message.get("role") == "user"), "")
    scenario = next((item for item in SCENARIOS if item.prompt.casefold() == str(prompt).casefold()), None)
    outputs = [message for message in messages if message.get("role") == "tool"]
    message: dict[str, Any] = {"role": "assistant"}

    if scenario is None:
        message["content"] = "Offline mode replays six fixed scenarios. Choose an example in the UI, or run tool-agent demo --offline. Configure a model for arbitrary prompts."
    elif outputs:
        rendered = [json.dumps(json.loads(output["content"]), ensure_ascii=False) for output in outputs]
        message["content"] = "Scripted demo result (fixture data):\n" + "\n".join(rendered)
    else:
        message["tool_calls"] = [
            {"id": f"demo_{index}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}} for index, (name, arguments) in enumerate(scenario.calls)
        ]

    return {"choices": [{"message": message, "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}], "usage": {"prompt_tokens": 0, "completion_tokens": 0}}


def _fixture(path: str) -> dict[str, Any]:
    fixtures: dict[str, dict[str, Any]] = {
        "/geocoding": {"results": [{"name": "Berlin", "country": "Germany", "latitude": 52.52, "longitude": 13.41}]},
        "/weather": {"current": {"time": "2026-12-04T12:00", "temperature_2m": 7.0, "relative_humidity_2m": 81, "wind_speed_10m": 12.0}},
        "/currency": {"base": "EUR", "date": "2026-12-04", "rates": {"USD": 1.08}},
        "/wikipedia": {"query": {"search": [{"pageid": 974, "title": "Ada Lovelace", "snippet": "Ada Lovelace was an English mathematician and writer."}]}},
    }
    return fixtures.get(path, {"error": "Unknown fixture route"})


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        logger.debug("offline_http_request")

    def _respond(self, payload: dict[str, Any], status: int = 200) -> None:
        content = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        payload = _fixture(urlsplit(self.path).path)
        self._respond(payload, 404 if "error" in payload else 200)

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            self._respond({"error": "Unknown fixture route"}, 404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > 2_000_000:
            self._respond({"error": "Invalid request length"}, 400)
            return

        try:
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
                raise ValueError("Invalid request")

            self._respond(_completion(payload))
        except (ValueError, KeyError, TypeError, AttributeError):
            self._respond({"error": "Invalid fixture request"}, 400)


@contextmanager
def offline_settings(settings: Settings) -> Iterator[Settings]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    try:
        yield settings.model_copy(
            update={
                "openai_base_url": base + "/v1",
                "openai_model": "scripted-offline-fixture",
                "openai_api_key": SecretStr(""),
                "openai_extra_body": {},
                "weather_geocoding_url": base + "/geocoding",
                "weather_forecast_url": base + "/weather",
                "currency_url": base + "/currency",
                "wikipedia_url": base + "/wikipedia",
                "database_path": None,
            }
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
