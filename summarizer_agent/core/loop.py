"""The agent loop: prompt the model, run requested tools, repeat until done."""

from __future__ import annotations

from typing import Any, Callable

from ..models.base import Model
from .types import (
    AgentState,
    Message,
    ModelResponse,
    RunResult,
    ToolCall,
    ToolResult,
    ToolSpec,
)

ToolFn = Callable[..., Any]


class AgentLoop:
    def __init__(
        self,
        model: Model,
        tools: dict[str, tuple[ToolSpec, ToolFn]],
        system_prompt: str,
        max_steps: int = 10,
    ) -> None:
        raise NotImplementedError

    def run(self, task: str) -> RunResult:
        """Drive the loop from an initial task until a stop condition is hit."""
        raise NotImplementedError

    def step(self, state: AgentState) -> AgentState:
        """Execute one model call plus any resulting tool calls."""
        raise NotImplementedError

    def _call_model(self, messages: list[Message]) -> ModelResponse:
        """Send the conversation to the model with the available tool specs."""
        raise NotImplementedError

    def _execute_tool_calls(self, calls: list[ToolCall]) -> list[ToolResult]:
        """Dispatch each tool call to its registered function."""
        raise NotImplementedError

    def _should_stop(self, state: AgentState, response: ModelResponse) -> bool:
        """Decide whether the loop is finished."""
        raise NotImplementedError
