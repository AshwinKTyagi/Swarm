"""Tools only the summarizer agent uses.

- Git history: locate the last benchmark and read history since then.
- Visualize: render the history summary as a visual report.
"""

from __future__ import annotations

from typing import Any


def find_last_benchmark(repo_path: str) -> str:
    """Return the ref (tag/commit) of the most recent benchmark."""
    raise NotImplementedError


def get_commits_since(repo_path: str, ref: str) -> list[dict[str, Any]]:
    """List commits after `ref`: sha, author, date, message."""
    raise NotImplementedError


def get_diff_stats(repo_path: str, ref: str) -> dict[str, Any]:
    """Per-file insertions/deletions between `ref` and HEAD."""
    raise NotImplementedError


# --- Visualize: render the history summary as a visual report ---
def build_summary_data(
    commits: list[dict[str, Any]], diff_stats: dict[str, Any]
) -> dict[str, Any]:
    """Aggregate raw git data into chart-ready series."""
    raise NotImplementedError


def render_report(summary: dict[str, Any], narrative: str, out_path: str) -> str:
    """Write the visual summary (e.g. HTML) to `out_path` and return the path."""
    raise NotImplementedError
