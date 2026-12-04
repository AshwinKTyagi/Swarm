"""Tests for AgentLoop, driven by a scripted fake model and dummy tools.

Run from the repo root with:
    python3 -m pytest tests/test_loop.py
"""
from __future__ import annotations

import pytest

from agentkit.core.loop import AgentLoop
from agentkit.core.types import (
    Message,
    ModelResponse,
    StopReason,
    ToolCall,
    ToolSpec,
)
from agentkit.models.base import Capabilities


class FakeModel:
    """Returns pre-scripted assistant messages in order and records each call."""

    name = "fake"

    def __init__(self, script: list[Message]) -> None:
        self._script = iter(script)
        self.calls: list[tuple[list[Message], list[ToolSpec] | None]] = []

    @property
    def capabilities(self) -> Capabilities:
        return Capabilities(native_tool_calling=True)

    def complete(self, messages, tools=None) -> ModelResponse:
        self.calls.append((list(messages), tools))
        return ModelResponse(next(self._script))


def assistant(content: str = "", *calls: ToolCall) -> Message:
    return Message("assistant", content, list(calls))


ECHO_SPEC = ToolSpec("echo", "Upper-case some text.", {"type": "object"})
TOOLS = {"echo": (ECHO_SPEC, lambda text: text.upper())}


def make_loop(script: list[Message], **kwargs) -> tuple[AgentLoop, FakeModel]:
    model = FakeModel(script)
    return AgentLoop(model, TOOLS, "system prompt", **kwargs), model


class TestInit:
    def test_rejects_max_steps_below_one(self):
        with pytest.raises(ValueError):
            AgentLoop(FakeModel([]), TOOLS, "sys", max_steps=0)

    def test_specs_passed_to_model(self):
        loop, model = make_loop([assistant("done")])
        loop.run("task")
        assert model.calls[0][1] == [ECHO_SPEC]


class TestFinish:
    def test_immediate_answer(self):
        loop, _ = make_loop([assistant("the answer")])
        result = loop.run("task")
        assert result.stop_reason is StopReason.FINISHED
        assert result.output == "the answer"

    def test_tool_round_trip_message_order(self):
        loop, model = make_loop([
            assistant("", ToolCall("c1", "echo", {"text": "hi"})),
            assistant("final"),
        ])
        result = loop.run("task")

        assert result.stop_reason is StopReason.FINISHED
        assert result.output == "final"
        roles = [m.role for m in result.state.messages]
        assert roles == ["system", "user", "assistant", "tool", "assistant"]
        tool_msg = result.state.messages[3]
        assert tool_msg.content == "HI"
        assert tool_msg.tool_call_id == "c1"
        # The second model call saw the tool result.
        assert model.calls[1][0][-1] is tool_msg


class TestToolErrors:
    def test_unknown_tool_is_reported_not_raised(self):
        loop, _ = make_loop([
            assistant("", ToolCall("c1", "nope", {})),
            assistant("final"),
        ])
        result = loop.run("task")
        assert result.stop_reason is StopReason.FINISHED
        tool_msg = result.state.messages[3]
        assert "Unknown tool 'nope'" in tool_msg.content
        assert tool_msg.tool_call_id == "c1"

    def test_tool_exception_is_reported_not_raised(self):
        loop, _ = make_loop([
            assistant("", ToolCall("c1", "echo", {})),  # missing `text`
            assistant("final"),
        ])
        result = loop.run("task")
        assert result.stop_reason is StopReason.FINISHED
        assert result.state.messages[3].content.startswith("TypeError:")

    def test_every_call_gets_one_result(self):
        loop, _ = make_loop([
            assistant(
                "",
                ToolCall("a", "echo", {"text": "x"}),
                ToolCall("b", "nope", {}),
                ToolCall("c", "echo", {}),
            ),
            assistant("final"),
        ])
        result = loop.run("task")
        ids = [m.tool_call_id for m in result.state.messages if m.role == "tool"]
        assert ids == ["a", "b", "c"]


class TestStopConditions:
    def test_max_steps(self):
        script = [assistant("", ToolCall(str(i), "echo", {"text": "x"})) for i in range(5)]
        loop, model = make_loop(script, max_steps=3)
        result = loop.run("task")
        assert result.stop_reason is StopReason.MAX_STEPS
        assert len(model.calls) == 3

    def test_model_error(self):
        loop, model = make_loop([])

        def boom(*args, **kwargs):
            raise RuntimeError("backend down")

        model.complete = boom
        result = loop.run("task")
        assert result.stop_reason is StopReason.ERROR
        assert "backend down" in result.output
