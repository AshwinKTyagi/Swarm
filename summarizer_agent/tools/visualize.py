"""Render the history summary as a visual report."""

from __future__ import annotations

from typing import Any


def build_summary_data(
    commits: list[dict[str, Any]], diff_stats: dict[str, Any]
) -> dict[str, Any]:
    """Aggregate raw git data into chart-ready series."""
    raise NotImplementedError


def render_report(summary: dict[str, Any], narrative: str, out_path: str) -> str:
    """Write the visual summary (e.g. HTML) to `out_path` and return the path."""
    raise NotImplementedError
