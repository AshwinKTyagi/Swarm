"""Model protocol and capability profile.

Every backend implements `Model`. The loop inspects `Capabilities` to decide
whether to use native tool calling or fall back to the text protocol.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..core.types import Message, ModelResponse, ToolSpec


@dataclass(frozen=True)
class Capabilities:
    """What a model backend can do natively."""

    native_tool_calling: bool = False
    json_mode: bool = False
    vision: bool = False
    streaming: bool = False
    max_context_tokens: int = 8192
    max_output_tokens: int = 2048


@runtime_checkable
class Model(Protocol):
    """Interface every model backend must satisfy."""

    name: str

    @property
    def capabilities(self) -> Capabilities: ...

    def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
    ) -> ModelResponse: ...
