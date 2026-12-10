"""Shared data types for the agent loop.

Pure data containers only; no behavior lives here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


@dataclass
class ToolSpec:
    """Description of a tool the model may call."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema


@dataclass
class ToolCall:
    """A tool invocation requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    """The outcome of executing a ToolCall."""

    call_id: str
    content: Any
    is_error: bool = False


@dataclass
class Message:
    """A single turn in the conversation."""

    role: Role
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    is_error: bool = False  # role="tool" only: the tool call failed


@dataclass
class ModelResponse:
    """Normalized output from any model backend."""

    message: Message
    raw: Any = None
    usage: dict[str, int] = field(default_factory=dict)


class StopReason(str, Enum):
    FINISHED = "finished"
    MAX_STEPS = "max_steps"
    ERROR = "error"


@dataclass
class AgentState:
    """Mutable state carried across loop iterations."""

    messages: list[Message] = field(default_factory=list)
    step: int = 0
    scratch: dict[str, Any] = field(default_factory=dict)


@dataclass
class RunResult:
    """Final result returned by the loop."""

    output: Any
    stop_reason: StopReason
    state: AgentState
