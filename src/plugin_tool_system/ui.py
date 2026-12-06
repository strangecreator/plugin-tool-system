"""Gradio interface with an answer, step table and expandable full trace."""

from typing import Any
from collections.abc import Callable

import gradio as gr

from plugin_tool_system.config import Settings
from plugin_tool_system.errors import AppError
from plugin_tool_system.offline import SCENARIOS
from plugin_tool_system.runtime import agent_runtime


def make_handler(settings: Settings, *, offline: bool) -> Callable[[str], tuple[str, list[list[Any]], dict[str, Any]]]:
    def respond(prompt: str) -> tuple[str, list[list[Any]], dict[str, Any]]:
        try:
            with agent_runtime(settings, offline=offline) as agent:
                result = agent.run(prompt)
        except AppError as exc:
            return exc.message, [], {"status": "failed", "error": exc.as_dict()}

        rows = [[event.step, event.kind, event.name, event.status, event.duration_ms] for event in result.trace]
        return result.answer or (result.error or {}).get("message", "Run finished."), rows, result.model_dump()

    return respond


def build_ui(settings: Settings, *, offline: bool = False) -> gr.Blocks:
    mode = "Offline · scripted HTTP fixtures" if offline else f"Live · {settings.openai_model}"
    demo = gr.Blocks(title="Tool Atlas · Plugin Tool System", analytics_enabled=False)
    with demo:
        gr.Markdown(f"# Tool Atlas\nA small agent with five tools and a trace you can inspect.\n\n**{mode}**")
        if offline:
            gr.Markdown("Choose an example below. This mode exercises the real agent loop with fixed HTTP responses and sample data.")

        prompt = gr.Textbox(label="Your request", placeholder="Calculate a result, check the weather, query data, or look up a fact…", lines=3, max_lines=6)
        run = gr.Button("Run agent", variant="primary")
        gr.Examples(examples=[[scenario.prompt] for scenario in SCENARIOS], inputs=prompt, label="Try a complete scenario")
        answer = gr.Textbox(label="Answer", lines=6, interactive=False)
        steps = gr.Dataframe(
            headers=["Step", "Kind", "Tool / model", "Status", "Duration (ms)"], datatype=["number", "str", "str", "str", "number"], interactive=False, label="Execution steps"
        )
        with gr.Accordion("Inspect arguments, results and usage", open=False):
            trace = gr.JSON(label="Full trace")

        handler = make_handler(settings, offline=offline)
        run.click(handler, inputs=prompt, outputs=[answer, steps, trace], api_name="run_agent", concurrency_limit=2)
        prompt.submit(handler, inputs=prompt, outputs=[answer, steps, trace], api_name="submit_request", concurrency_limit=2)
        gr.Markdown("Tools: calculator · weather · exchange rates · read-only SQL · Wikipedia. Installed entry-point plugins extend the same registry.")

    demo.queue(max_size=16, default_concurrency_limit=2)
    return demo
