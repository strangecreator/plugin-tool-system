"""Opt-in checks. Run with: uv run pytest -m slow -o addopts=''"""

import pytest

from plugin_tool_system.config import Settings
from plugin_tool_system.offline import SCENARIOS
from plugin_tool_system.runtime import agent_runtime


@pytest.mark.slow
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[scenario.name for scenario in SCENARIOS])
def test_real_model_and_services(scenario: object) -> None:
    settings = Settings()
    settings.require_model()
    with agent_runtime(settings) as agent:
        result = agent.run(scenario.prompt)

    assert result.status == "completed", result.model_dump()
    expected = {name for name, _ in scenario.calls}
    successful = {event.name for event in result.trace if event.kind == "tool" and event.status == "completed"}
    assert expected <= successful, result.model_dump()
    assert result.answer.strip()
