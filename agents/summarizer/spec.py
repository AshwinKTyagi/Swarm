"""Registry entry for the summarizer (see agents/registry.py)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from agentkit.config import settings
from agentkit.core.types import RunResult
from agentkit.models.base import Model
from agentkit.runlog import RunLog

from ..registry import AgentSpec, Option, RunFn
from .agent import SummarizerAgent

REPORT_NAME = "report.html"


def make_run(extra_out_paths: tuple[str, ...] = ()) -> RunFn:
    """A run function writing out_dir/report.html, plus a copy at each extra path."""
    def run(model: Model, repo: str, options: dict[str, Any], out_dir: Path,
            log: RunLog | None) -> RunResult:
        agent = SummarizerAgent(model, repo, str(out_dir / REPORT_NAME),
                                max_steps=options["max_steps"],
                                extra_out_paths=extra_out_paths)
        return agent.run(options["request"], benchmark=options["benchmark"],
                         scope=options["scope"], log=log)
    return run


_cfg = settings().get("agents", {}).get("summarizer", {})

SPEC = AgentSpec(
    name="summarizer",
    description="Summarizes what changed in a git repository since a benchmark, "
                "file by file, as an HTML report.",
    run=make_run(),
    report_name=REPORT_NAME,
    options=[
        Option("request", "Request", "textarea",
               help="What to summarize, in plain words. Blank: everything since the benchmark."),
        Option("benchmark", "Benchmark", "text", _cfg.get("benchmark", "HEAD~1"),
               help="Start point when the request names none."),
        Option("scope", "Scope", "text", help="Folder or file to limit the report to."),
        Option("max_steps", "Max steps", "int", _cfg.get("max_steps", 10),
               help="Model turns before giving up."),
    ],
)
