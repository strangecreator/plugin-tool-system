"""Run the six live acceptance scenarios and save credential-free evidence."""

import json
import argparse
import platform
from pathlib import Path
from datetime import UTC, datetime
from importlib.metadata import version

from plugin_tool_system.config import Settings
from plugin_tool_system.logging import configure_logging
from plugin_tool_system.offline import SCENARIOS
from plugin_tool_system.runtime import agent_runtime

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=Path("artifacts/live-check.json"))

args = parser.parse_args()

settings = Settings()
configure_logging(settings.log_level)

records = []


with agent_runtime(settings) as agent:
    for scenario in SCENARIOS:
        result = agent.run(scenario.prompt)
        expected = {name for name, _ in scenario.calls}
        successful = {event.name for event in result.trace if event.kind == "tool" and event.status == "completed"}
        passed = result.status == "completed" and expected <= successful and bool(result.answer.strip())
        records.append({"scenario": scenario.name, "prompt": scenario.prompt, "passed": passed, **result.model_dump()})


report = {
    "checked_at": datetime.now(UTC).isoformat(),
    "python": platform.python_version(),
    "platform": platform.system(),
    "package_version": version("plugin-tool-system"),
    "provider_base_url": settings.openai_base_url,
    "model": settings.openai_model,
    "method": "A scenario passes when the agent completes, successfully executes every expected tool, and produces a nonempty answer.",
    "passed": sum(record["passed"] for record in records),
    "total": len(records),
    "results": records,
}


args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

raise SystemExit(0 if report["passed"] == report["total"] else 1)
