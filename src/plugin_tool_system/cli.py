"""Human-friendly CLI. Application output goes to stdout and JSON logs to stderr."""

import json
from typing import Annotated

import typer
from pydantic import ValidationError
from pydantic_settings import SettingsError

from plugin_tool_system.agent import RunResult
from plugin_tool_system.tools import build_registry
from plugin_tool_system.config import Settings
from plugin_tool_system.errors import AppError
from plugin_tool_system.logging import configure_logging
from plugin_tool_system.offline import SCENARIOS
from plugin_tool_system.runtime import agent_runtime

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False, help="Run an extensible tool-calling agent and inspect every step.")


def _settings() -> Settings:
    try:
        settings = Settings()
    except ValidationError as exc:
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors(include_input=False))
        typer.echo(f"Invalid configuration in: {fields}. Check .env.example.", err=True)
        raise typer.Exit(2) from exc
    except SettingsError as exc:
        typer.echo("Invalid JSON in environment configuration. Check OPENAI_EXTRA_BODY in .env.example.", err=True)
        raise typer.Exit(2) from exc

    configure_logging(settings.log_level)
    return settings


def _error(exc: AppError) -> None:
    typer.echo(f"{exc.code}: {exc.message}", err=True)
    raise typer.Exit(2)


def _render(result: RunResult, *, as_json: bool, trace: bool) -> None:
    if as_json:
        typer.echo(result.model_dump_json(indent=2))
        return

    typer.echo(result.answer or (result.error or {}).get("message", "Run finished."))
    if trace:
        for event in result.trace:
            typer.echo(f"  {event.step}. {event.kind} / {event.name}: {event.status} ({event.duration_ms:.1f} ms)")


@app.command()
def ask(
    prompt: Annotated[str, typer.Argument(help="The request to send to the agent.")],
    offline: Annotated[bool, typer.Option(help="Use scripted local HTTP fixtures for the six demo prompts.")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit a machine-readable result with the full trace.")] = False,
    trace: Annotated[bool, typer.Option(help="Show a compact execution trace.")] = False,
) -> None:
    settings = _settings()
    try:
        with agent_runtime(settings, offline=offline) as agent:
            result = agent.run(prompt)
    except AppError as exc:
        _error(exc)
        return

    _render(result, as_json=as_json, trace=trace)
    if result.status != "completed":
        raise typer.Exit(1)


@app.command()
def demo(
    offline: Annotated[bool, typer.Option(help="Run fully offline through a scripted local HTTP server.")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit all six results as JSON.")] = False,
) -> None:
    settings = _settings()
    results = []
    try:
        with agent_runtime(settings, offline=offline) as agent:
            for scenario in SCENARIOS:
                result = agent.run(scenario.prompt)
                results.append({"scenario": scenario.name, "prompt": scenario.prompt, **result.model_dump()})
                if not as_json:
                    typer.echo(f"\n[{scenario.name}] {scenario.prompt}")
                    _render(result, as_json=False, trace=True)
    except AppError as exc:
        _error(exc)

    if as_json:
        typer.echo(json.dumps(results, ensure_ascii=False, indent=2))

    if any(result["status"] != "completed" or any(event["kind"] == "tool" and event["status"] == "failed" for event in result["trace"]) for result in results):
        raise typer.Exit(1)


@app.command("tools")
def list_tools() -> None:
    """List built-in and installed plugin schemas without contacting a model."""
    settings = _settings()
    try:
        typer.echo(json.dumps(build_registry(plugins=settings.enable_plugins).schemas(), ensure_ascii=False, indent=2))
    except AppError as exc:
        _error(exc)


@app.command()
def ui(
    offline: Annotated[bool, typer.Option(help="Use scripted HTTP fixtures.")] = False,
    host: Annotated[str, typer.Option(help="Bind address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 7860,
) -> None:
    """Launch the Gradio demo and its step-by-step trace viewer."""
    from plugin_tool_system.ui import build_ui

    settings = _settings()
    try:
        if not offline:
            settings.require_model()

        build_registry(plugins=settings.enable_plugins)
        build_ui(settings, offline=offline).launch(server_name=host, server_port=port, share=False, quiet=True, show_error=False)
    except AppError as exc:
        _error(exc)
