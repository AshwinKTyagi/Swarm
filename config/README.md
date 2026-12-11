# config

Settings for running agents.

- `settings.toml`: model choice and per-agent settings. Shared defaults go at the top level, and each agent gets its own `[agents.<name>]` table that overrides them. So far only the `[models]` table is read: `agentkit.config.model_tier` uses it to choose each model's prompt tier (`small` or `large`).
- API keys, server addresses and other machine-specific values come **only from environment variables**, never from files in the repo. `.env.example` lists the variables; copy it to `.env` in the repo root (gitignored) and fill it in. `agentkit/config.py` loads that `.env` automatically; variables already set in your shell take precedence.

## Variables

| Variable | Used by | Default |
| --- | --- | --- |
| `OLLAMA_HOST` | `agentkit.models.ollama_model.OllamaModel` | `http://localhost:11434` |
| `ANTHROPIC_API_KEY` | `agentkit.models.claude_model.ClaudeModel` | none; falls back to an `ant auth login` profile |
