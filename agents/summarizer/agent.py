"""Summarizer agent: visual summary of git history since the last benchmark."""

from __future__ import annotations

from agentkit.core.loop import AgentLoop
from agentkit.core.types import RunResult
from agentkit.models.base import Model


class SummarizerAgent:
    def __init__(self, model: Model, repo_path: str, out_path: str) -> None:
        raise NotImplementedError

    def build_loop(self) -> AgentLoop:
        """Wire the model, tools (agentkit.tools.git + .tools), and prompts/system.md into a loop."""
        raise NotImplementedError

    def run(self) -> RunResult:
        """Produce the visual summary report."""
        raise NotImplementedError


def main() -> None:
    """CLI entrypoint."""
    raise NotImplementedError


if __name__ == "__main__":
    main()
