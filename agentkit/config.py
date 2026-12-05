"""Environment-based settings.

Values come from environment variables
See config/.env.example for the variables.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OLLAMA_HOST = "http://localhost:11434"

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
