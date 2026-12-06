# Tool Atlas · Plugin Tool System

[![CI](https://github.com/strangecreator/plugin-tool-system/actions/workflows/ci.yml/badge.svg)](https://github.com/strangecreator/plugin-tool-system/actions/workflows/ci.yml)

A small, complete Python application that lets an LLM call tools, inspect their results and answer a request. It includes a typed plugin registry, five built-in tools, a CLI and a Gradio interface showing every model and tool step.

**Repository:** [strangecreator/plugin-tool-system](https://github.com/strangecreator/plugin-tool-system) · **Image:** [Docker Hub](https://hub.docker.com/r/strangecreator/plugin-tool-system)

## Try it in one command

From a clone, with [uv](https://docs.astral.sh/uv/getting-started/installation/) installed:

```bash
uv run --locked tool-agent demo --offline
```

This exercises arithmetic, weather, currency conversion, SQL, Wikipedia and a request that uses two tools. The offline demo starts a temporary loopback HTTP server with **scripted model and public-service responses**. It exercises the real model → tool → model path using fixture data. Live mode performs actual model inference through the configured HTTP provider.

For the browser demo, run:

```bash
docker compose up --build
```

Open [localhost:7860](http://localhost:7860), choose an example and click **Run agent**. The answer, execution table and expandable JSON trace show the complete run. Compose v2 starts one application service, capped at one CPU and 1 GB of RAM.

The published image also runs the CLI directly:

```bash
docker run --rm strangecreator/plugin-tool-system:latest demo --offline
```

## Run with a real model

Create `.env` from `.env.example`, then set the provider URL, model identifier and API key:

```bash
cp .env.example .env
uv run --locked tool-agent ask "Calculate 19 * 23 and convert 50 EUR to USD." --trace
uv run --locked tool-agent ui
```

The supplied example targets DeepSeek. The same application supports OpenAI-compatible chat-completions endpoints by changing environment variables. `OPENAI_BASE_URL` is the prefix before `/chat/completions`, such as `https://api.deepseek.com` or `http://localhost:11434/v1`. Choose a model with native function calling.

For a local Ollama model already installed and served:

```bash
OPENAI_BASE_URL=http://localhost:11434/v1 OPENAI_MODEL=qwen2.5:3b \
OPENAI_API_KEY=local OPENAI_EXTRA_BODY='{}' uv run --locked tool-agent ask "Calculate 18 * 24." --trace
```

For live inference inside the container:

```bash
docker run --rm --env-file .env -p 127.0.0.1:7860:7860 \
  strangecreator/plugin-tool-system:latest ui --host 0.0.0.0
```

When a model server runs on the Docker Desktop host, use `host.docker.internal` in its URL. The application loads credentials only at runtime. `.env` is excluded from Git and Docker build contexts.

## Architecture

```mermaid
flowchart TD
    CLI[Typer CLI] --> Runtime[Runtime and resource ownership]
    UI[Gradio answer and trace viewer] --> Runtime
    Runtime --> Agent[Bounded agent loop]
    Agent <-->|HTTP chat completions| Model[Configured model provider]
    Agent --> Registry[Registry and argument validation]
    Entry[Installed Python entry points] --> Registry
    Registry --> Calc[AST calculator]
    Registry --> SQL[Read-only SQLite]
    Registry --> Web[Weather / currency / Wikipedia]
    Registry --> Plugin[Third-party tools]
    Web --> HTTP[HTTP adapters with timeouts and retries]
    Agent --> Trace[RunResult and structured trace]
    Trace --> CLI
    Trace --> UI
```

The agent sends JSON schemas to the model. Each returned tool call is validated, executed and appended to the conversation with its `tool_call_id`. The model then receives the results and either requests another tool or returns a final answer. Multiple calls in one response execute in order. Runs have independent histories.

| Decision | Reason |
|---|---|
| `Tool` protocol plus a registry | Every built-in and external plugin implements the same small contract. The agent stays independent of tool implementations. |
| Python package entry points | Plugins are installable distributions. Discovery uses standard package metadata and requires zero edits to the core application. |
| Pydantic argument models | One definition provides runtime validation, defaults and the JSON schema sent to the model. |
| Direct HTTP adapter | Model transport, request limits and provider compatibility remain visible and easy to mock. Model choice comes entirely from configuration. |
| Synchronous, bounded loop | The execution order is easy to explain and audit. Network timeouts, retry limits and run budgets bound built-in operations. |
| Structured result envelopes | Validation and tool errors reach the model as data, allowing correction in the next round. Unexpected plugin errors produce sanitized messages. |
| Stateless UI callbacks | Concurrent requests get independent clients and histories. The CLI and UI use the same application core. |

The selected topic is in-process Python plugins, so a separate MCP server or agent framework would add a second integration layer. The protocol is small enough to wrap an MCP client in a future plugin if process isolation or remote tools become a requirement.

```text
src/plugin_tool_system/
  contracts.py       Tool protocol, argument base model and execution context
  registry.py        Registration, entry-point discovery, validation and results
  agent.py           Model → tool → model loop and trace types
  model.py           OpenAI-compatible chat-completions adapter
  http.py            HTTP response limits, bounded retries and error handling
  tools/             Calculator, SQLite and three public-data adapters
  config.py          Validated environment configuration
  logging.py         Structured JSON logs
  runtime.py         HTTP client and offline-server lifetimes
  offline.py         Six scripted demo scenarios and fixture HTTP server
  cli.py / ui.py     Typer and Gradio interfaces
examples/word-count-plugin/  Independently packaged example plugin
tests/                      Offline suite and opt-in live tests
scripts/                    Installed-plugin and live acceptance checks
```

## Tools and execution limits

| Tool | Behavior | Bounds and data source |
|---|---|---|
| `calculator` | Numeric arithmetic with `+ - * / // % **` and parentheses | AST evaluation, 500 input characters, 128 nodes, depth 32, exponent magnitude 100, finite results up to `1e100` |
| `weather` | Resolves a city and returns current temperature, humidity and wind | Open-Meteo geocoding and forecast APIs, first matching city, explicit coordinates, UTC timestamp and units |
| `currency` | Converts an amount using a daily reference exchange rate | Frankfurter API, three-letter codes, reference date, four decimal places in the numeric result |
| `sql_query` | Runs one read-only SQLite query | Read-only connection and SQLite authorizer, 100 returned rows, 100,000 VM instructions or one second, restricted SQL functions |
| `wikipedia` | Searches English Wikipedia | Up to five results, HTML removed from snippets, 600 characters per snippet and source links |

Without `DATABASE_PATH`, SQL uses an in-memory sample table `products(name, category, price, stock)` with four rows. The expected total is:

```sql
SELECT SUM(price * stock) AS inventory_value FROM products;
-- 1200*5 + 80*20 + 4*100 + 2*200 = 8400
```

Set `DATABASE_PATH` to an existing SQLite file for your own data. Inspect its schema through `sqlite_master`. Container users can mount the file read-only and set `DATABASE_PATH=/data/example.sqlite`.

Tool arguments are capped at 16,000 characters, tool output at 32,000 characters and HTTP responses at 2 MB. Unknown tools, invalid JSON, duplicate call identifiers, API failures and exhausted budgets appear in the trace. Calculator and SQL restrictions have dedicated adversarial tests.

## Install a plugin

The example package adds a `word_count` tool:

```bash
uv pip install --no-deps ./examples/word-count-plugin
uv run --no-sync python scripts/check_plugin.py
uv run --no-sync tool-agent tools
```

Its distribution declares:

```toml
[project.entry-points."plugin_tool_system.tools"]
word_count = "word_count_plugin:create_tools"
```

The factory returns tools implementing `name`, `description`, `arguments_model` and `execute(arguments, context)`. `FunctionTool` adapts a regular Python function. The registry loads each factory once per runtime, validates arguments and wraps each result as `{"ok": true, "data": ...}` or `{"ok": false, "error": ...}`.

Duplicate names and broken factories fail startup with an actionable error. `ENABLE_PLUGINS=false` enables only built-in tools. Plugins execute as trusted Python code in the application process. Install packages you control. `uv sync` restores the locked environment and removes separately installed example packages, so the plugin commands use `--no-sync` after installation.

## Configuration and CLI

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_BASE_URL` | Required for live mode | Model endpoint prefix |
| `OPENAI_MODEL` | Required for live mode | Provider model identifier |
| `OPENAI_API_KEY` | Empty | Bearer token, optional for local servers |
| `OPENAI_EXTRA_BODY` | `{}` | Additional provider options, such as disabling DeepSeek thinking mode |
| `DATABASE_PATH` | Empty | Existing SQLite file, otherwise sample database |
| `MAX_ROUNDS` / `MAX_TOOL_CALLS` | `8` / `16` | Per-run model request and tool-call budgets |
| `MAX_TOKENS` | `1500` | Per-response model output budget |
| `HTTP_TIMEOUT` / `HTTP_RETRIES` | `30` / `2` | Per-operation timeout in seconds and retries after the first attempt |
| `ENABLE_PLUGINS` | `true` | Discover installed tool plugins |
| `LOG_LEVEL` | `INFO` | JSON logging verbosity |

`WEATHER_GEOCODING_URL`, `WEATHER_FORECAST_URL`, `CURRENCY_URL` and `WIKIPEDIA_URL` override the public-service endpoints. HTTP 429 and selected 5xx responses, plus connection failures, receive bounded exponential retries. Model retries may add billable requests.

```bash
uv run tool-agent --help
uv run tool-agent tools
uv run tool-agent ask "Calculate (125 * 8) / 4." --json
uv run tool-agent demo --offline --json > offline-demo.json
```

JSON results go to stdout and structured operational logs go to stderr. Logs contain event names, run IDs, tool names, status and timing. Full prompts, arguments and results are available through the explicitly requested trace. CLI exit codes are `0` for success, `1` for failed or exhausted runs and `2` for configuration or startup errors.

## Testing and automation

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run pre-commit install
uv run pre-commit run --all-files
```

The default pytest run blocks network sockets. Public services and model requests use `respx` mocks. Tests marked `enable_socket` exercise only the local offline HTTP server and UI integration. The suite uses shared fixtures, parameterized inputs and injected failure responses. Coverage includes branches and all application modules, with an enforced threshold of **85%**.

Opt-in live tests use the configured model and actual public services:

```bash
uv run pytest -m slow -o addopts=''
uv run python scripts/check_live.py --output artifacts/live-check.json
```

These commands make billable model API requests. Normal tests and GitHub Actions use fixtures exclusively.

GitHub Actions runs Ruff, format checks, strict mypy and pytest on Python 3.12 and 3.13, verifies the installed example plugin, builds a Docker image and exercises its CLI and UI. The release workflow publishes AMD64 and ARM64 images when `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` repository secrets are configured. The submission image can also be published using an authenticated local Docker client.

## Operational scope

The application targets Python 3.12–3.14 and Linux/macOS, with Docker as the portable runtime. A 1 GB container is sufficient for the demo. Inference runs at the configured HTTP endpoint, so application execution uses CPU and ordinary memory. A local model server has its own memory requirements.

Live mode requires access to the selected model provider, Open-Meteo, Frankfurter and English Wikipedia. Provider quotas and public API availability affect live runs. Weather uses the first geocoding match and returns its coordinates for inspection. Exchange rates are dated reference rates. Wikipedia results are short search excerpts. Third-party plugins own their side effects and execution time.

The UI binds to loopback by default and provides a single-request workflow with an inspectable trace. Public multi-user deployment would require authentication, per-user quotas and a deployment-specific privacy policy. The fixture server is ephemeral and listens on loopback. Compose uses a read-only filesystem with temporary storage for Gradio.

## API references

- [DeepSeek function calling](https://api-docs.deepseek.com/guides/tool_calls/) documents the model/tool message exchange.
- [Python entry-point specification](https://packaging.python.org/en/latest/specifications/entry-points/) defines package discovery metadata.
- [Open-Meteo API](https://open-meteo.com/en/docs), [Frankfurter API](https://frankfurter.dev/) and [MediaWiki search API](https://www.mediawiki.org/wiki/API:Search) describe the public-data adapters.

Code is MIT licensed. Wikipedia excerpts carry CC BY-SA attribution and source links.
