"""Tests for the agent registry and the summarizer's spec, with a scripted fake model.

Run from the repo root with:
    python3 -m pytest tests/test_registry.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentkit.core.types import Message, ModelResponse, StopReason, ToolCall
from agentkit.models.base import Capabilities
from agentkit.runlog import RunLog
from agents import registry
from agents.registry import AgentSpec, Option, run_agent

REPO_ROOT = Path(__file__).resolve().parent.parent


class FakeModel:
    # A name listed in [models] so the summarizer can pick a prompt tier; no API is called.
    name = "claude-haiku-5-5"
    capabilities = Capabilities(native_tool_calling=True)

    def __init__(self, script: list[Message]) -> None:
        self._script = iter(script)

    def complete(self, messages, tools=None) -> ModelResponse:
        return ModelResponse(next(self._script))


def report_script() -> list[Message]:
    return [
        Message("assistant", "", [ToolCall("1", "file_history", {
            "file_name": "a.py", "line_additions": 3, "line_deletions": 1, "summary": "Added a."})]),
        Message("assistant", "", [ToolCall("2", "render_report", {"overall_summary": "One file."})]),
        Message("assistant", "Done."),
    ]


class TestOption:
    def test_blank_is_default(self):
        assert Option("n", "N", "int", 5).coerce("  ") == 5

    def test_int(self):
        assert Option("n", "N", "int", 5).coerce("7") == 7

    def test_unknown_option_rejected(self):
        spec = AgentSpec("x", "", run=lambda *a: None, options=[Option("a", "A")])
        with pytest.raises(ValueError):
            spec.coerce_options({"b": 1})


class TestDiscovery:
    def test_summarizer_registered(self):
        spec = registry.get("summarizer")
        assert spec.report_name == "report.html"
        assert {o.name for o in spec.options} == {"request", "benchmark", "scope", "max_steps"}

    def test_describe_is_json(self):
        json.dumps([s.describe() for s in registry.all_specs()])

    def test_unknown_agent(self):
        with pytest.raises(KeyError):
            registry.get("nope")


class TestRunAgent:
    def test_summarizer_writes_report_into_run_folder(self, tmp_path):
        spec = registry.get("summarizer")
        log = RunLog(tmp_path, agent="summarizer", model=FakeModel.name)
        result = run_agent(spec, FakeModel(report_script()), str(REPO_ROOT),
                           spec.coerce_options({}), log.dir, log)

        assert result.stop_reason is StopReason.FINISHED
        assert (log.dir / "report.html").is_file()
        meta = json.loads((log.dir / "meta.json").read_text())
        assert meta["report"] == "report.html"
        assert meta["status"] == "finished"

    def test_extra_out_path_gets_markdown(self, tmp_path):
        from agents.summarizer.spec import SPEC, make_run
        import dataclasses
        md = tmp_path / "copy.md"
        spec = dataclasses.replace(SPEC, run=make_run((str(md),)))
        run_agent(spec, FakeModel(report_script()), str(REPO_ROOT),
                  spec.coerce_options({}), tmp_path)
        assert (tmp_path / "report.html").is_file()
        assert md.read_text().lstrip().startswith("#")

    def test_exception_becomes_error_and_finishes_log(self, tmp_path):
        def boom(*args):
            raise RuntimeError("bad")
        spec = AgentSpec("boom", "", run=boom, report_name="report.html")
        log = RunLog(tmp_path, agent="boom", model="m")
        result = run_agent(spec, FakeModel([]), ".", {}, log.dir, log)

        assert result.stop_reason is StopReason.ERROR
        meta = json.loads((log.dir / "meta.json").read_text())
        assert meta["status"] == "error"
        assert meta["report"] is None
