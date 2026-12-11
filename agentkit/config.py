"""Settings.

Machine-specific values come from environment variables (see
config/.env.example). Shared, committed settings come from
config/settings.toml.
"""
from __future__ import annotations

import os
import tomllib
from functools import cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = REPO_ROOT / "config" / "settings.toml"
DEFAULT_OLLAMA_HOST = "http://localhost:11434"
MODEL_TIERS = ("small", "large")

_loaded = False


def load_env() -> None:
    """Load the repo-root .env once"""
    global _loaded
    if not _loaded:
        load_dotenv(REPO_ROOT / ".env", override=False)
        _loaded = True


def ollama_host() -> str:
    """URL of the Ollama server to use"""
    load_env()
    return os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST


@cache
def settings() -> dict[str, Any]:
    """Parsed config/settings.toml, read once."""
    with SETTINGS_PATH.open("rb") as f:
        return tomllib.load(f)


def model_tier(name: str) -> str:
    """Tier ("small" or "large") a model is listed under in [models]."""
    models = settings().get("models", {})
    tiers = [tier for tier in MODEL_TIERS if name in models.get(tier, [])]
    if len(tiers) != 1:
        problem = "is not listed" if not tiers else "is listed under both tiers"
        raise ValueError(
            f"Model {name!r} {problem} in [models] in {SETTINGS_PATH}; "
            f"list it under exactly one of {MODEL_TIERS}."
        )
    return tiers[0]
