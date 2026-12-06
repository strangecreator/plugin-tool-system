"""Minimal OpenAI-compatible chat-completions adapter."""

from typing import Any, Literal

from pydantic import Field, BaseModel, ValidationError, field_validator

from plugin_tool_system.http import JSONHTTP
from plugin_tool_system.config import Settings
from plugin_tool_system.errors import AppError


class FunctionCall(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    arguments: str = Field(max_length=32_000)


class ToolCall(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    type: Literal["function"] = "function"
    function: FunctionCall


class AssistantMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str | None = Field(default=None, max_length=64_000)
    tool_calls: list[ToolCall] = Field(default_factory=list, max_length=64)
    reasoning_content: str | None = None

    @field_validator("tool_calls", mode="before")
    @classmethod
    def normalize_calls(cls, value: Any) -> Any:
        return [] if value is None else value

    def wire(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True, exclude={"tool_calls"} if not self.tool_calls else set())


class Choice(BaseModel):
    message: AssistantMessage
    finish_reason: str | None = None


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1)
    usage: dict[str, Any] = Field(default_factory=dict)


class ModelClient:
    def __init__(self, settings: Settings, http: JSONHTTP) -> None:
        settings.require_model()
        self.settings = settings
        self.http = http

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> tuple[AssistantMessage, dict[str, Any]]:
        key = self.settings.openai_api_key.get_secret_value()
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        payload = {
            **self.settings.openai_extra_body,
            "model": self.settings.openai_model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "max_tokens": self.settings.max_tokens,
            "stream": False,
        }
        response = self.http.request("POST", self.settings.openai_base_url + "/chat/completions", headers=headers, json=payload)
        try:
            completion = Completion.model_validate(response)
        except ValidationError as exc:
            raise AppError("model_response", "The model returned an invalid chat-completions response.") from exc

        choice = completion.choices[0]
        if choice.finish_reason in {"length", "content_filter"}:
            raise AppError("model_incomplete", f"The model stopped with finish_reason={choice.finish_reason}. Adjust the request or token budget.")

        message = choice.message
        if not message.tool_calls and not (message.content or "").strip():
            raise AppError("model_response", "The model returned an empty answer without a tool call.")

        return message, completion.usage
