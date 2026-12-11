"""Tests for the AgentLoop observers and RunLog, with a scripted fake model.

Run from the repo root with:
    python3 -m pytest tests/test_runlog.py
"""
from __future__ import annotations

import json
from pathlib import Path

from agentkit.core.loop import AgentLoop
from agentkit.core.types import Message, ModelResponse, StopReason, ToolCall, ToolSpec
from agentkit.models.base import Capabilities
from agentkit.runlog import RunLog


class RawResponse:
    """Stands in for a pydantic provider response."""

    def __init__(self, n: int) -> None:
        self.n = n

    def model_dump(self, mode: str = "python") -> dict:
        return {"n": self.n, "content": [{"type": "thinking", "thinking": f"step {self.n}"}]}


class FakeModel:
    name = "fake"
    capabilities = Capabilities(native_tool_calling=True)

    def __init__(self, script: list[Message]) -> None:
        self._script = iter(script)
        self._n = 0

    def complete(self, messages, tools=None) -> ModelResponse:
        self._n += 1
        return ModelResponse(next(self._script), RawResponse(self._n),
                             {"input_tokens": 10, "output_tokens": 2})


ECHO = ToolSpec("echo", "Echo text.", {"type": "object", "properties": {"text": {"type": "string"}}})
SCRIPT = [
    Message("assistant", "", [ToolCall("c1", "echo", {"text": "hi"})]),
    Message("assistant", "", [ToolCall("c2", "missing", {})]),
    Message("assistant", "Done."),
]


def make_loop(**observers) -> AgentLoop:
    return AgentLoop(FakeModel(list(SCRIPT)), {"echo": (ECHO, lambda text: text)},
                     "system prompt", **observers)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_observers_see_every_message_and_response():
    messages, responses = [], []
    result = make_loop(on_message=messages.append,
                       on_response=lambda step, resp, secs: responses.append((step, secs))).run("go")

    assert result.stop_reason is StopReason.FINISHED
    assert messages == result.state.messages
    assert [step for step, _ in responses] == [1, 2, 3]
    assert all(secs >= 0 for _, secs in responses)


def test_failing_observer_does_not_stop_the_run():
    def boom(*_):
        raise RuntimeError("observer broke")

    result = make_loop(on_message=boom, on_response=boom).run("go")
    assert result.stop_reason is StopReason.FINISHED
    assert result.output == "Done."


def test_runlog_writes_transcript_responses_and_meta(tmp_path):
    log = RunLog(tmp_path, agent="test", model="fake:7b", settings={"request": "go"})
    result = make_loop(on_message=log.on_message, on_response=log.on_response).run("go")
    folder = log.finish(result, report=None)

    assert folder.parent == tmp_path and folder.name.endswith("_test_fake-7b")

    transcript = read_jsonl(folder / "transcript.jsonl")
    assert [m["role"] for m in transcript] == [
        "system", "user", "assistant", "tool", "assistant", "tool", "assistant"]
    assert transcript[2]["tool_calls"] == [{"id": "c1", "name": "echo", "arguments": {"text": "hi"}}]
    assert transcript[3]["content"] == "hi" and not transcript[3]["is_error"]
    assert transcript[5]["is_error"]  # unknown tool
    assert [m["index"] for m in transcript] == list(range(7))

    responses = read_jsonl(folder / "responses.jsonl")
    assert [r["step"] for r in responses] == [1, 2, 3]
    assert responses[0]["raw"]["content"][0]["thinking"] == "step 1"

    meta = json.loads((folder / "meta.json").read_text())
    assert meta["status"] == "finished"
    assert meta["steps"] == 3 and meta["messages"] == 7
    assert meta["usage"] == {"input_tokens": 30, "output_tokens": 6}
    assert meta["settings"] == {"request": "go"}
    assert meta["output"] == "Done."


def test_runlog_is_readable_while_running_and_after_interrupt(tmp_path):
    log = RunLog(tmp_path, agent="test", model="fake")
    log.on_message(Message("user", "go"))
    # Line-buffered: the record is on disk before finish().
    assert read_jsonl(log.dir / "transcript.jsonl")[0]["content"] == "go"
    assert json.loads((log.dir / "meta.json").read_text())["status"] == "running"

    log.finish()
    assert json.loads((log.dir / "meta.json").read_text())["status"] == "interrupted"


def test_runlog_folders_never_collide(tmp_path):
    a = RunLog(tmp_path, agent="test", model="fake")
    b = RunLog(tmp_path, agent="test", model="fake")
    assert a.dir != b.dir
    a.finish(); b.finish()
