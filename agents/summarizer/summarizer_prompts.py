"""System prompts for the git history agent.

Prompt text lives in prompts/*.md:
  answer_format.md  shared by every tier, inserted at {answer_format}
  large.md          for models under [models].large in config/settings.toml
  small.md          for models under [models].small in config/settings.toml

Each tier file must contain {answer_format} and {today} exactly once.
Edit the answer format only in answer_format.md.
"""

from datetime import date
from functools import cache
from pathlib import Path

from agentkit.config import MODEL_TIERS, model_tier
from agentkit.models.base import Model

PROMPTS_DIR = Path(__file__).parent / "prompts"
PLACEHOLDERS = ("{answer_format}", "{today}")


@cache
def _read(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


def build_system_prompt(model: Model, today: date | None = None) -> str:
    """Return the system prompt for the model's tier in config/settings.toml."""
    return build_tier_prompt(model_tier(model.name), today)


def build_tier_prompt(tier: str, today: date | None = None) -> str:
    """Return the system prompt for a tier ("large" or "small")."""
    if tier not in MODEL_TIERS:
        raise ValueError(f"Unknown tier {tier!r}; expected one of {MODEL_TIERS}")

    template = _read(tier)
    for placeholder in PLACEHOLDERS:
        count = template.count(placeholder)
        if count != 1:
            raise ValueError(f"{tier}.md must contain {placeholder} once, found {count}")

    today = today or date.today()
    # str.replace instead of str.format so other braces in the .md files stay literal.
    return (
        template
        .replace("{answer_format}", _read("answer_format"))
        .replace("{today}", today.isoformat())
    )


if __name__ == "__main__":
    # Sanity check: both tiers build and contain the shared format verbatim.
    shared = _read("answer_format")
    for name in MODEL_TIERS:
        prompt = build_tier_prompt(name)
        assert shared in prompt, f"{name} tier is missing the shared format"
        print(f"=== {name} ===\n{prompt}\n")