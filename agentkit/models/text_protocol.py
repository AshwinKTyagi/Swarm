"""JSON-in-prompt fallback for models without native tool calling.

Wraps any raw text-completion function and makes it look like a `Model`:
tool specs are rendered into the prompt, and the model is asked to reply
with a JSON object that is parsed back into ToolCalls or a final answer.
"""

from __future__ import annotations

from typing import Any, Callable

from ..core.types import Message, ModelResponse, ToolCall, ToolSpec
from .base import Capabilities

RawCompletion = Callable[[str], str]


class TextProtocolModel:
    """Adapts a raw `prompt -> text` completion into the `Model` protocol."""

    def __init__(
        self,
        name: str,
        complete_fn: RawCompletion,
        capabilities: Capabilities | None = None,
    ) -> None:
        raise NotImplementedError

    @property
    def capabilities(self) -> Capabilities:
        raise NotImplementedError

    def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
    ) -> ModelResponse:
        """Render prompt, call the raw completion, parse the reply."""
        raise NotImplementedError

    def render_prompt(self, messages: list[Message], tools: list[ToolSpec]) -> str:
        """Flatten the conversation and tool instructions into one prompt string."""
        raise NotImplementedError

    def render_tool_instructions(self, tools: list[ToolSpec]) -> str:
        """Describe the tools and the required JSON reply format."""
        raise NotImplementedError

    def parse_response(self, text: str) -> ModelResponse:
        """Turn the model's raw text into a ModelResponse."""
        raise NotImplementedError

    def extract_json(self, text: str) -> dict[str, Any] | None:
        """Pull the first JSON object out of free-form text, tolerating noise."""
        raise NotImplementedError

    def to_tool_calls(self, payload: dict[str, Any]) -> list[ToolCall]:
        """Convert a parsed JSON payload into ToolCall objects."""
        raise NotImplementedError
