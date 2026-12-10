"""The agent loop: prompt the model, run requested tools, repeat until done."""

from __future__ import annotations

from typing import Any, Callable

from ..models.base import Model
from .types import (
    AgentState,
    Message,
    ModelResponse,
    StopReason,
    RunResult,
    ToolCall,
    ToolResult,
    ToolSpec,
)

ToolFn = Callable[..., Any]


class AgentLoop:
    def __init__(
        self,
        model: Model,
        tools: dict[str, tuple[ToolSpec, ToolFn]],
        system_prompt: str,
        max_steps: int = 10,
    ) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be at least 1")
        
        self.model = model
        self.tools = tools
        
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        
        # Built once; passed to the model on every call.
        self._specs: list[ToolSpec] = [spec for spec, _ in tools.values()]

    def run(self, task: str) -> RunResult:
        """Drive the loop from an initial task until a stop condition is hit."""
        
        system_message = Message('system', self.system_prompt)
        init_message = Message('user', task)
        
        state = AgentState([system_message, init_message])
        
        try:
            while state.step < self.max_steps:
                self.step(state)
                
                if 'done' in state.scratch:
                    return RunResult(
                        state.messages[-1].content,
                        StopReason.FINISHED,
                        state)
                    
        except Exception as e:
            return RunResult(
                str(e),
                StopReason.ERROR,
                state)
            
        
        return RunResult(
            state.messages[-1].content,
            StopReason.MAX_STEPS,
            state)
            
            
    def step(self, state: AgentState) -> AgentState:
        """Execute one model call plus any resulting tool calls."""
                
        response = self._call_model(state.messages)
        state.step += 1
        
        state.messages.append(response.message)
        
        if self._should_stop(state, response):
            state.scratch['done'] = True
            return state
        
        tool_results = self._execute_tool_calls(response.message.tool_calls)
        
        for tr in tool_results:
            tool_message = Message(
                'tool',
                str(tr.content),
                tool_call_id=tr.call_id,
                is_error=tr.is_error,
            )
            state.messages.append(tool_message)
        
        return state

    def _call_model(self, messages: list[Message]) -> ModelResponse:
        """Send the conversation to the model with the available tool specs."""
        return self.model.complete(messages, self._specs)

    def _execute_tool_calls(self, calls: list[ToolCall]) -> list[ToolResult]:
        """Dispatch each tool call to its registered function."""
        tool_results = []
        
        for c in calls:
            tool_entry = self.tools.get(c.name)
            if tool_entry is None:
                tool_results.append(ToolResult(
                    c.id,
                    (
                        f"Unknown tool '{c.name}'. "
                        f"Available tools are '{', '.join(self.tools)}'"
                    ),
                    is_error=True
                ))
                
                continue
            
            _, tool_fn = tool_entry
            try:
                output = tool_fn(**c.arguments)
                tool_results.append(ToolResult(
                    c.id,
                    content = output
                ))
            except Exception as e:
                tool_results.append(ToolResult(
                    c.id, 
                    f"{type(e).__name__}: {e}",
                    is_error=True
                ))
                
            
        return tool_results
            

    def _should_stop(self, state: AgentState, response: ModelResponse) -> bool:
        """Decide whether the loop is finished.

        The model is done when it replies without requesting any tools.
        The max_steps limit is enforced separately in run().
        """
        return not response.message.tool_calls
