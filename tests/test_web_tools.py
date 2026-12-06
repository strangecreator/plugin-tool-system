import json

import httpx
import respx
import pytest

from plugin_tool_system.registry import Registry
from plugin_tool_system.contracts import ToolContext


def test_weather(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter) -> None:
    geo = respx_mock.get(context.settings.weather_geocoding_url).respond(json={"results": [{"name": "Berlin", "country": "Germany", "latitude": 52.52, "longitude": 13.41}]})
    forecast = respx_mock.get(context.settings.weather_forecast_url).respond(
        json={
            "current": {
                "time": "2026-12-04T12:00",
                "temperature_2m": 7.0,
                "relative_humidity_2m": 81,
                "wind_speed_10m": 12,
            }
        }
    )
    result = registry.execute("weather", '{"city":"Berlin"}', context)
    assert result["data"]["current"]["temperature_2m"] == 7
    assert result["data"]["units"]["time"] == "UTC"
    assert geo.calls[0].request.url.params["name"] == "Berlin"
    assert forecast.calls[0].request.url.params["latitude"] == "52.52"
    assert "authorization" not in geo.calls[0].request.headers


@pytest.mark.parametrize(("payload", "code"), [({}, "city_missing"), ({"results": []}, "city_missing"), ({"results": [{"latitude": 200}]}, "upstream_schema")])
def test_weather_errors(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter, payload: dict, code: str) -> None:
    respx_mock.get(context.settings.weather_geocoding_url).respond(json=payload)
    assert registry.execute("weather", '{"city":"Atlantis"}', context)["error"]["code"] == code


def test_currency_conversion(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(context.settings.currency_url).respond(json={"base": "EUR", "date": "2026-12-04", "rates": {"USD": 1.08}})
    result = registry.execute("currency", '{"base":"eur","target":"usd","amount":100}', context)
    assert result["data"]["converted"] == 108
    assert result["data"]["date"] == "2026-12-04"
    assert route.calls[0].request.url.params == httpx.QueryParams({"base": "EUR", "symbols": "USD"})


def test_currency_identity_avoids_network(registry: Registry, context: ToolContext) -> None:
    result = registry.execute("currency", '{"base":"EUR","target":"EUR","amount":12.5}', context)
    assert result["data"]["converted"] == 12.5
    assert result["data"]["source"] == "identity"


@pytest.mark.parametrize(
    "payload",
    [
        {"base": "EUR", "date": "x", "rates": {}},
        {"base": "USD", "date": "x", "rates": {"USD": 1}},
        {"base": "EUR", "date": "x", "rates": {"USD": -1}},
        {"base": "EUR", "date": "x", "rates": {"USD": 1e15}},
    ],
)
def test_currency_missing(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter, payload: dict) -> None:
    respx_mock.get(context.settings.currency_url).respond(json=payload)
    assert registry.execute("currency", '{"base":"EUR","target":"USD","amount":10}', context)["error"]["code"] == "currency_missing"


def test_wikipedia_strips_markup_and_keeps_source(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(context.settings.wikipedia_url).respond(
        json={
            "query": {
                "search": [
                    {"pageid": 974, "title": "Ada Lovelace", "snippet": '<span class="searchmatch">Ada</span> &amp; mathematics.'},
                    {"pageid": 123, "title": "Other", "snippet": "ignored"},
                ]
            }
        }
    )
    result = registry.execute("wikipedia", '{"query":"Ada Lovelace","limit":1}', context)
    assert result["data"]["results"] == [{"title": "Ada Lovelace", "snippet": "Ada & mathematics.", "url": "https://en.wikipedia.org/?curid=974"}]
    assert route.calls[0].request.url.params["srlimit"] == "1"


@pytest.mark.parametrize("payload", [{"query": {"search": []}}, {"error": {"info": "service issue"}}])
def test_wikipedia_empty_or_error(registry: Registry, context: ToolContext, respx_mock: respx.MockRouter, payload: dict) -> None:
    respx_mock.get(context.settings.wikipedia_url).respond(json=payload)
    result = registry.execute("wikipedia", '{"query":"unknown"}', context)
    assert result["data"]["results"] == [] if "query" in payload else result["error"]["code"] == "upstream_schema"


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("currency", {"amount": -1, "base": "EUR", "target": "USD"}),
        ("currency", {"amount": "10", "base": "EUR", "target": "USD"}),
        ("currency", {"amount": 10, "base": "EURO", "target": "USD"}),
        ("wikipedia", {"query": "a", "limit": 6}),
        ("weather", {"city": ""}),
    ],
)
def test_tool_input_validation(registry: Registry, context: ToolContext, name: str, args: dict) -> None:
    assert registry.execute(name, json.dumps(args), context)["error"]["code"] == "invalid_arguments"
