"""Model backends. `make_model` builds one by backend name or model id."""

from __future__ import annotations

from .base import Model

BACKENDS = ("claude", "ollama")


def make_model(backend: str, name: str) -> Model:
    """Build a model adapter; an empty backend is inferred from the model name."""
    backend = backend or ("claude" if name.startswith("claude") else "ollama")
    if backend == "claude":
        from .claude_model import ClaudeModel
        return ClaudeModel(name)
    if backend == "ollama":
        from .ollama_model import OllamaModel
        return OllamaModel(name)
    raise ValueError(f"Unknown backend {backend!r}; expected one of {BACKENDS}")
