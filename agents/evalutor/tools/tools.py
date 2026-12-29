"""Every tool the evaluator agent can call, in one place.

- grader: save_grades (grader.py)
- report: file_history, render_report (visualize.py)

"""

from __future__ import annotations

from typing import Any, Callable

from agentkit.core.types import ToolSpec


ToolFn = Callable[..., Any]
ToolEntry = tuple[ToolSpec, ToolFn]




def build_tools(repo_path: str, out_path: str) -> dict[str, ToolEntry]:
    """All evaluator tools for one run, keyed by tool name."""
        
    return {}

