"""A separately packaged plugin, discovered through Python entry points."""

from typing import Any

from pydantic import Field

from plugin_tool_system.contracts import Tool, Arguments, ToolContext, FunctionTool


class WordCountArguments(Arguments):
    text: str = Field(max_length=10_000)


def word_count(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    text = str(arguments["text"])
    return {"words": len(text.split()), "characters": len(text)}


def create_tools() -> list[Tool]:
    return [FunctionTool("word_count", "Count whitespace-separated words and Unicode characters in text.", WordCountArguments, word_count)]
