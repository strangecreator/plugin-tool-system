import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import respx
import pytest
from conftest import completion
from typer.testing import CliRunner

from plugin_tool_system.cli import app
from plugin_tool_system.config import Settings
from plugin_tool_system.errors import AppError
from plugin_tool_system.offline import SCENARIOS, offline_settings
from plugin_tool_system.runtime import agent_runtime

runner = CliRunner()


def test_cli_help_and_tools() -> None:
    assert runner.invoke(app, ["--help"]).exit_code == 0
    result = runner.invoke(app, ["tools"])
    assert result.exit_code == 0
    assert len(json.loads(result.stdout)) >= 5


@pytest.mark.parametrize("command", [["ask", "hi"], ["demo"], ["ui"]])
def test_cli_missing_configuration(command: list[str]) -> None:
    result = runner.invoke(app, command)
    assert result.exit_code == 2
    assert "OPENAI_BASE_URL" in result.stderr


def test_cli_invalid_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTP_RETRIES", "secret-invalid-value")
    result = runner.invoke(app, ["tools"])
    assert result.exit_code == 2
    assert "http_retries" in result.stderr and "secret-invalid-value" not in result.stderr


def test_cli_malformed_json_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_EXTRA_BODY", "secret-invalid-json")
    result = runner.invoke(app, ["tools"])
    assert result.exit_code == 2
    assert "OPENAI_EXTRA_BODY" in result.stderr and "secret-invalid-json" not in result.stderr


@pytest.mark.enable_socket
def test_offline_demo_cli() -> None:
    result = runner.invoke(app, ["demo", "--offline", "--json"])
    assert result.exit_code == 0, result.output
    results = json.loads(result.stdout)
    assert len(results) == 6
    assert all(item["status"] == "completed" for item in results)
    assert sum(item["tool_calls"] for item in results) == 7
    assert all(json.loads(line)["event"] for line in result.stderr.splitlines())
    readable = runner.invoke(app, ["demo", "--offline"])
    assert readable.exit_code == 0 and "[wikipedia]" in readable.stdout


@pytest.mark.enable_socket
def test_offline_ask_and_failure() -> None:
    result = runner.invoke(app, ["ask", SCENARIOS[0].prompt, "--offline", "--trace"])
    assert result.exit_code == 0 and "250.0" in result.stdout and "tool / calculator" in result.stdout
    structured = runner.invoke(app, ["ask", SCENARIOS[0].prompt, "--offline", "--json"])
    assert json.loads(structured.stdout)["status"] == "completed"
    failure = runner.invoke(app, ["ask", " ", "--offline"])
    assert failure.exit_code == 1 and "Enter a prompt" in failure.stdout


def test_live_cli_with_mocked_model(monkeypatch: pytest.MonkeyPatch, respx_mock: respx.MockRouter) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", "https://model.example/v1")
    monkeypatch.setenv("OPENAI_MODEL", "test")
    monkeypatch.setenv("HTTP_RETRIES", "0")
    respx_mock.post("https://model.example/v1/chat/completions").respond(401)
    assert runner.invoke(app, ["demo", "--json"]).exit_code == 1


def test_cli_plugin_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("plugin_tool_system.cli.build_registry", Mock(side_effect=AppError("plugin_load", "Plugin failed.")))
    assert runner.invoke(app, ["tools"]).exit_code == 2


def test_ui_launch_command(monkeypatch: pytest.MonkeyPatch) -> None:
    ui = Mock()
    monkeypatch.setattr("plugin_tool_system.ui.build_ui", Mock(return_value=ui))
    result = runner.invoke(app, ["ui", "--offline", "--port", "7865"])
    assert result.exit_code == 0
    assert ui.launch.call_args.kwargs["server_port"] == 7865
    assert ui.launch.call_args.kwargs["share"] is False


@pytest.mark.enable_socket
def test_offline_server_protocol_and_shutdown(settings: Settings) -> None:
    with offline_settings(settings) as local, httpx.Client(timeout=2) as client:
        base = local.openai_base_url.removesuffix("/v1")
        assert client.get(base + "/missing").status_code == 404
        assert client.post(base + "/missing", json={}).status_code == 404
        assert client.post(base + "/v1/chat/completions", content=b"").status_code == 400
        assert client.post(base + "/v1/chat/completions", content=b"{").status_code == 400
        assert client.post(base + "/v1/chat/completions", json=[]).status_code == 400
        response = client.post(base + "/v1/chat/completions", json={"messages": [{"role": "user", "content": "arbitrary"}]})
        assert "fixed scenarios" in response.json()["choices"][0]["message"]["content"]

    with httpx.Client(timeout=0.1) as client, pytest.raises(httpx.ConnectError):
        client.get(base)


@pytest.mark.enable_socket
def test_ui_handler_and_layout(settings: Settings) -> None:
    from plugin_tool_system.ui import build_ui, make_handler

    answer, rows, trace = make_handler(settings, offline=True)(SCENARIOS[0].prompt)
    assert "250.0" in answer and len(rows) == 3 and trace["status"] == "completed"
    answer, rows, trace = make_handler(Settings(_env_file=None), offline=False)("Hi")
    assert trace["error"]["code"] == "configuration" and rows == []
    answer, _, trace = make_handler(settings, offline=True)(" ")
    assert "Enter a prompt" in answer and trace["status"] == "failed"

    with build_ui(settings, offline=True) as ui:
        config = ui.get_config_file()
        assert config["title"] == "Tool Atlas · Plugin Tool System"
        assert any(component["type"] == "json" for component in config["components"])


def test_runtime_live_with_mocked_transport(settings: Settings, respx_mock: respx.MockRouter) -> None:
    respx_mock.post("https://model.example/v1/chat/completions").respond(json=completion("Hello"))
    with agent_runtime(settings) as agent:
        assert agent.run("Hi").answer == "Hello"


def test_example_plugin_contract(context: object) -> None:
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "examples/word-count-plugin/src/word_count_plugin/__init__.py"
    spec = importlib.util.spec_from_file_location("example_plugin", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tool = module.create_tools()[0]
    assert tool.execute({"text": "Hello typed plugins"}, context) == {"words": 3, "characters": 19}
