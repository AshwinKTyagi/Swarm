"""Model for Claude via the Anthropic API (native tool calling)."""
from __future__ import annotations

import logging
from typing import Any

import anthropic

from ..config import load_env
from ..core.types import Message, ModelResponse, ToolSpec, ToolCall
from .base import Capabilities

logger = logging.getLogger(__name__)

# Known-good capability profiles, keyed by exact model id.
# max_output_tokens is what we send as max_tokens. Non-streaming requests
# should stay around 16k to avoid HTTP timeouts; go higher only with streaming.
PRESETS: dict[str, Capabilities] = {
    "claude-opus-5-5": Capabilities(
        native_tool_calling=True,
        json_mode=True,
        vision=True,
        streaming=True,
        max_context_tokens=1_000_000,
        max_output_tokens=16000,
    ),
    "claude-haiku-5-5": Capabilities(
        native_tool_calling=True,
        json_mode=True,
        vision=True,
        streaming=True,
        max_context_tokens=1_000_000,
        max_output_tokens=16000,
    ),
}

# Models that accept the API's server-side refusal fallback. Claude Haiku 5.5
# doesn't, so a refusal there comes back as stop_reason="refusal".
SERVER_FALLBACK_MODELS = {"claude-opus-5-5"}


class ClaudeModel:
    """`Model` protocol for Claude models."""

    def __init__(
        self,
        name: str = "claude-haiku-5-5",
        capabilities: Capabilities | None = None,
        effort: str = "low",
    ) -> None:
        self.name = name

        if capabilities is None:
            capabilities = PRESETS.get(name)
            if capabilities is None:
                logger.warning(
                    "No capability preset for Claude model %r; using defaults.", name
                )
                capabilities = Capabilities()
        self._capabilities = capabilities

        # Credentials: ANTHROPIC_API_KEY
        load_env()
        self._client = anthropic.Anthropic()

        # Request settings that don't change between calls.
        # - Thinking is on by default for both Opus 5.5 and Haiku 5.5 and counts
        #   toward max_tokens; effort controls how much (API default "medium").
        # - fallbacks="default": if a safety classifier declines a request, the
        #   API re-runs it on a fallback model instead of returning a refusal.
        #   Needs the beta endpoint (client.beta.messages) and the beta flag.
        self._request_kwargs: dict[str, Any] = {
            "model": name,
            "max_tokens": capabilities.max_output_tokens,
            "output_config": {"effort": effort},
        }
        if name in SERVER_FALLBACK_MODELS:
            self._request_kwargs["betas"] = ["server-side-fallback-2026-07-01"]
            self._request_kwargs["fallbacks"] = "default"

        # Raw response.content for each assistant Message we produced, keyed by
        # id(message). Message has no field for thinking blocks, which must be
        # sent back unchanged, so format_messages replays these instead. The
        # Message is stored too, to keep its id from being reused.
        self._raw_turns: dict[int, tuple[Message, list[Any]]] = {}

    @property
    def capabilities(self) -> Capabilities:
        return self._capabilities

    def complete(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
    ) -> ModelResponse:
        """Send the conversation to Claude and normalize the reply.

        
        """
        # format_messages pulls the system prompt out and returns it separately.
        system, claude_messages = self.format_messages(messages)
        claude_tools = self.format_tools(tools)

        # Only send optional fields when set
        kwargs: dict[str, Any] = {**self._request_kwargs, "messages": claude_messages}
        
        if system:
            kwargs["system"] = system
        if claude_tools:
            kwargs["tools"] = claude_tools

        response = self._client.beta.messages.create(**kwargs)
        return self.parse_response(response)

    def parse_response(self, response: anthropic.types.Message) -> ModelResponse:
        """Turn a Claude response into a ModelResponse."""
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        
        tool_calls: list[ToolCall] = []
        content = ""
        
        if response.stop_reason == 'refusal':
            logger.error(
                "Claude Refusal: %r", response.stop_details
            )
            return ModelResponse(
                message = Message(
                    role='assistant',
                    content=str(response.content) or "",
                    tool_calls=[]
                ),
                raw=response,
                usage={
                    "input_tokens":input_tokens or 0,
                    "output_tokens":output_tokens or 0,
                }, 
            )
        elif response.stop_reason == 'max_tokens':
            logger.error(
                "Claude Max Tokens: %r", response.stop_details
            )
            return ModelResponse(
                message = Message(
                    role='assistant',
                    content=str(response.content) or "",
                    tool_calls=[]
                ),
                raw=response,
                usage={
                    "input_tokens":input_tokens or 0,
                    "output_tokens":output_tokens or 0,
                }, 
            )

        msg_blocks = response.content
        
        for blk in msg_blocks:
            if blk.type == 'text':
                content += blk.text + '\n'
            elif blk.type == 'tool_use':
                tool_calls.append(
                    ToolCall(
                        id=blk.id,
                        name=blk.name,
                        arguments=dict(blk.input or {})
                    )
                )

        message = Message(
            role="assistant",
            content=content[:-1],
            tool_calls=tool_calls,
        )
        self._raw_turns[id(message)] = (message, list(response.content))

        return ModelResponse(
            message=message,
            raw=response,
            usage={
                "input_tokens":input_tokens or 0,
                "output_tokens":output_tokens or 0,
            }, 
        )
            
    def format_messages(
        self, messages: list[Message]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """Convert agentkit Messages into (system, Claude message dicts)."""

        system_parts: list[str] = []
        output: list[dict[str, Any]] = []
        # tool_result blocks waiting to go out as one user message.
        pending_results: list[dict[str, Any]] = []

        def flush_results() -> None:
            if pending_results:
                output.append({"role": "user", "content": list(pending_results)})
                pending_results.clear()

        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append(msg.content)
                continue

            if msg.role == "tool":
                if msg.tool_call_id is None:
                    logger.warning("Tool message without tool_call_id; skipping.")
                    continue
                result: dict[str, Any] = {
                    "type": "tool_result",
                    "tool_use_id": msg.tool_call_id,
                    "content": msg.content,
                }
                if msg.is_error:
                    result["is_error"] = True
                pending_results.append(result)
                continue

            flush_results()

            if msg.role == "assistant":
                output.append({"role": "assistant", "content": self._assistant_blocks(msg)})
            else:
                output.append({"role": "user", "content": msg.content})

        flush_results()

        system = "\n\n".join(system_parts) or None
        return system, output

    def _assistant_blocks(self, msg: Message) -> list[Any]:
        """Content blocks for an assistant turn.

        If this Message came from parse_response, replay Claude's original
        blocks (thinking included) unchanged. Otherwise rebuild them from
        the Message's text and tool calls.
        """
        cached = self._raw_turns.get(id(msg))
        if cached is not None and cached[0] is msg:
            return list(cached[1])

        blocks: list[dict[str, Any]] = []
        if msg.content:  # the API rejects empty text blocks
            blocks.append({"type": "text", "text": msg.content})
        for tc in msg.tool_calls:
            blocks.append({
                "type": "tool_use",
                "id": tc.id,
                "name": tc.name,
                "input": tc.arguments,
            })
        return blocks

    def format_tools(self, tools: list[ToolSpec] | None) -> list[dict[str, Any]] | None:
        """Convert ToolSpecs into Claude tool dicts (None if empty).

        Claude's shape is {"name", "description", "input_schema"}; the schema
        is the same JSON Schema as ToolSpec.parameters.
        """
        if not tools:
            return None
        return [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.parameters,
            }
            for t in tools
        ]
