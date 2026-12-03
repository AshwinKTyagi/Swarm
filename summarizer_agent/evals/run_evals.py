"""Evals for the summarizer agent."""

from __future__ import annotations


def load_cases(path: str) -> list[dict]:
    """Load eval cases (repo fixture + expected properties)."""
    raise NotImplementedError


def score(case: dict, result: object) -> dict:
    """Score one agent run against its case."""
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
