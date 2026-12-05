"""Model usable for all ollama models which allow for tool calls"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import ollama

from ..config import ollama_host
from ..core.types import Message, ModelResponse, ToolCall, ToolSpec
from .base import Capabilities

logger = logging.getLogger(__name__)

# Known-good capability profiles, keyed by exact Ollama model name.
# max_context_tokens is what we actually send as num_ctx, not the model's
# theoretical maximum;
PRESETS: dict[str, Capabilities] = {
    "qwen2.5:7b": Capabilities(
        native_tool_calling=True,
        json_mode=True,
        max_context_tokens=16384,
        max_output_tokens=4096,
    ),
    # Ollama's phi4-mini template mangles tool-call history and tool results,
    # so route it through TextProtocolModel instead of native tool calling.
    "phi4-mini": Capabilities(
        native_tool_calling=False,
        json_mode=True,
        max_context_tokens=16384,
        max_output_tokens=2048,
    ),
}




class OllamaModel:
    """`Model` protocol for Ollama models"""

    def __init__(
        self,
        name: str = "qwen2.5:7b",
        capabilities: Capabilities | None = None,
        host: str | None = None,
    ) -> None:
        self.name = name
        self.host = host or ollama_host()
        self._client = ollama.Client(host=self.host)

        if capabilities is None:
            capabilities = PRESETS.get(name)
            if capabilities is None:
                logger.warning(
                    "No capability preset for Ollama model %r; using defaults.", name
                )
                capabilities = Capabilities()
        self._capabilities = capabilities

        # Ollama defaults num_ctx to a few thousand tokens and silently
        # truncates beyond that, so always pass it explicitly.
        self._options = {
            "num_ctx": capabilities.max_context_tokens,
            "num_predict": capabilities.max_output_tokens,
        }

    @property
    def capabilities(self) -> Capabilities:
        return self._capabilities
    
    def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None
    ) -> ModelResponse:
        """Send the conversation to Ollama and normalize the reply."""
        om = self.format_messages(messages)
        ts = self.format_tools(tools)

        response = self._client.chat(
            model=self.name,
            messages=om,
            tools=ts,
            options=self._options,
            stream=False,
            keep_alive="5m",
        )

        return self.parse_response(response)

    def parse_response(self, response: ollama.ChatResponse) -> ModelResponse:
        """Turn an Ollama ChatResponse into a ModelResponse.

        The reply is always role "assistant"; a tool request shows up as
        non-empty `tool_calls`, not as a different role.
        """
        msg = response.message

        tool_calls: list[ToolCall] = []
        for tc in msg.tool_calls or []:
            args = tc.function.arguments
            # The client returns a dict, but guard against a JSON string.
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    logger.warning(
                        "Unparseable arguments for tool %r: %r", tc.function.name, args
                    )
                    args = {}
            tool_calls.append(
                ToolCall(
                    # Ollama doesn't assign call ids, so mint our own.
                    id=uuid.uuid4().hex,
                    name=tc.function.name,
                    arguments=dict(args or {}),
                )
            )

        return ModelResponse(
            message=Message(
                role="assistant",
                content=msg.content or "",
                tool_calls=tool_calls,
            ),
            raw=response,
            usage={
                "input_tokens": response.prompt_eval_count or 0,
                "output_tokens": response.eval_count or 0,
            },
        )

    def format_messages(self, messages: list[Message]) -> list[dict[str, Any]]:
        """Convert agentkit Messages into Ollama chat message dicts."""
        ollama_messages: list[dict[str, Any]] = []
        
        # Ollama has no tool-call ids; tool results are matched by name.
        call_names: dict[str, str] = {}

        for m in messages:
            om: dict[str, Any] = {"role": m.role, "content": m.content}

            if m.tool_calls:
                for tc in m.tool_calls:
                    call_names[tc.id] = tc.name
                om["tool_calls"] = [
                    {"function": {"name": tc.name, "arguments": tc.arguments}}
                    for tc in m.tool_calls
                ]
                # For tool calls, drop content so model only gets tool call
                om["content"] = ""

            if m.role == "tool" and m.tool_call_id is not None:
                name = call_names.get(m.tool_call_id)
                if name is not None:
                    om["tool_name"] = name
                else:
                    logger.warning(
                        "Tool result references unknown call id %r.", m.tool_call_id
                    )

            ollama_messages.append(om)

        return ollama_messages

    def format_tools(self, tools: list[ToolSpec] | None) -> list[dict[str, Any]] | None:
        """Convert ToolSpecs into Ollama's function-tool format (None if empty)."""
        if not tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools
        ]
        