"""Every tool the summarizer agent can call, in one place.

- git:    read-only git commands (agentkit.tools.git)
- report: file_history, render_report (visualize.py)

Add a new tool by defining its spec next to its implementation and
registering the pair in `build_tools`.
"""

from __future__ import annotations

from typing import Any, Callable

from agentkit.core.types import ToolSpec
from agentkit.tools.git import GIT_TOOL_SPEC, GitTool

from .visualize import REPORT_TOOL_SPECS, ReportBuilder

ToolFn = Callable[..., Any]
ToolEntry = tuple[ToolSpec, ToolFn]


def _git_tool(git: GitTool) -> dict[str, ToolEntry]:
    spec = ToolSpec(
        GIT_TOOL_SPEC["name"],
        GIT_TOOL_SPEC["description"],
        GIT_TOOL_SPEC["input_schema"],
    )
    return {spec.name: (spec, git.run)}


def _report_tools(builder: ReportBuilder) -> dict[str, ToolEntry]:
    fns = builder.tool_functions()
    missing = {s.name for s in REPORT_TOOL_SPECS} ^ set(fns)
    if missing:
        raise RuntimeError(f"Report tool specs and functions don't match: {sorted(missing)}")
    return {s.name: (s, fns[s.name]) for s in REPORT_TOOL_SPECS}


def build_tools(
    repo_path: str, out_path: str, extra_out_paths: tuple[str, ...] = ()
) -> dict[str, ToolEntry]:
    """All summarizer tools for one run, keyed by tool name.

    The report tools share one ReportBuilder, so files recorded with
    file_history are in the report render_report writes.
    """
    git = GitTool(repo_path)
    tools: dict[str, ToolEntry] = {}
    for group in (_git_tool(git), _report_tools(ReportBuilder(out_path, extra_out_paths))):
        clash = tools.keys() & group.keys()
        if clash:
            raise RuntimeError(f"Duplicate tool names: {sorted(clash)}")
        tools.update(group)
    return tools

