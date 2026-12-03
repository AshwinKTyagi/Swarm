"""Git tools: locate the last benchmark and read history since then."""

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
