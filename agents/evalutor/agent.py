"""Evaluator agent: score and track stats of previous agent runs."""

from __future__ import annotations

from agentkit.core.loop import AgentLoop
from agentkit.core.types import RunResult
from agentkit.models.base import Model
from agentkit.runlog import RunLog

from .tools.tools import build_tools

class EvaluatorAgent:
    def __init__(self, model: Model, repo_path: str, out_path: str, max_steps: int = 10) -> None:
        self.model = model
        self.repo_path = repo_path
        self.out_path = out_path
        
        self.max_steps = max_steps
    
    def build_loop(self, log: RunLog | None = None) -> AgentLoop:
        return AgentLoop(
            model=self.model,
            tools=build_tools(repo_path=self.repo_path, out_path=self.out_path),
            system_prompt='',
            max_steps=self.max_steps,
            on_message=log.on_message if log else None,
            on_response=log.on_response if log else None,
        )