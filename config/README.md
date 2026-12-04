# config

Settings for running agents. Nothing reads these files yet; this is the convention to follow when that code gets written.

- `settings.toml`: model choice and per-agent settings. Shared defaults go at the top level, and each agent gets its own `[agents.<name>]` table that overrides them.
- API keys and other secrets come **only from environment variables**, never from files in the repo. `.env.example` lists the variables; copy it to `.env` in the repo root (gitignored) and fill it in.
