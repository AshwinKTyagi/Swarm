# Swarm

A multi-agent system (MAS) that can attach to any project. Each agent is a self-contained helper that works on a project alongside you.

Agents act as "shells" that a model drives to act on the project. They all share one framework, [`agentkit`](agentkit/), which provides the loop, the model adapters and the common tools, so any model can power any agent, open source or otherwise. Each agent adds only its own prompt, its own tools and the factory that wires them together. For now the user picks the model. Later, a controller agent will be able to change it.

## Quick start

```bash
# 1. install (Python 3.11+)
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 2. model access: either sign in with `ant auth login`, or
cp config/.env.example .env    # then set ANTHROPIC_API_KEY (or OLLAMA_HOST for local models)

# 3. start the API and the UI together; Ctrl-C stops both
./run                    # opens http://localhost:5173; --no-open to skip
```

`./run` uses `.venv` without you activating it. Set `API_PORT=` or `UI_PORT=` to change the ports. To run the two servers yourself, see [UI](#ui).

In the browser, pick an agent and a model, and press **Start run**. The transcript streams in as the run goes, and the report opens when it finishes.

Prefer the terminal? Run the summarizer directly with `python -m agents.summarizer.agent "what changed this week?" --open`.

## Agents

| Agent | Status | Purpose |
|-------|--------|---------|
| [`summarizer`](agents/summarizer/) | In progress: everything except the shared framework is a skeleton | Summarizes the code changed since a benchmark point in history (the last commit by default, configurable), file by file, with metadata. |

See each agent's own README for details.

## Layout

```
Swarm/
├── agentkit/          # shared framework, one copy
│   ├── core/          #   loop.py (AgentLoop), types.py
│   ├── models/        #   Model protocol, TextProtocolModel adapter
│   └── tools/         #   tools any agent might use (git.py)
├── agents/
│   ├── registry.py    # AgentSpec registry shared by the CLI and the API
│   └── summarizer/
│       ├── agent.py   # factory: picks tools, prompt, model -> AgentLoop
│       ├── spec.py    # registry entry: UI options + run function
│       ├── prompts/   # system.md
│       └── tools.py   # tools only this agent uses
├── server/            # API-only backend (JSON + SSE) over runs/
├── frontend/          # static web UI; talks to server/ over HTTP
├── runs/              # per-run logs and reports (gitignored)
├── evals/
│   └── summarizer/    # eval cases + runner, per agent
├── tests/             # unit tests for agentkit (fake model, dummy tools)
├── config/            # model choice, per-agent settings; API keys via env
└── pyproject.toml
```

## Shared design

- **Loop** (`agentkit/core/loop.py`): call the model, run the tools it requests, repeat until it finishes or hits the step limit.
- **Model layer** (`agentkit/models/`): every backend implements the `Model` protocol and declares a `Capabilities` profile. Models without native tool calling are wrapped in `TextProtocolModel`, which puts the tool specs in the prompt and parses a JSON reply back into tool calls. This lets the same loop run on any raw completion endpoint.
- **Tools**: narrowly scoped and safe by default. Tools more than one agent could use live in `agentkit/tools/` (for example `GitTool`, which can only run read-only git commands). Tools only one agent needs live in that agent's `tools.py`.
- **Agents** (`agents/<name>/`): a factory in `agent.py` that picks the model, tools and prompt and builds an `AgentLoop`.
- **Evals** (`evals/<name>/`): one folder per agent.

To add an agent, create `agents/<name>/` with `agent.py`, `prompts/system.md`, `spec.py` (its `AgentSpec`, see [`agents/registry.py`](agents/registry.py)) and (if needed) `tools.py`, add `evals/<name>/`, and give it an `[agents.<name>]` table in `config/settings.toml`. The `spec.py` is what makes it appear in the UI.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# run all tests from the repo root
python3 -m pytest
```

## UI

A local web UI for starting agent runs, watching the transcript live and browsing past runs and their reports. The backend and frontend are separate: `server/` is a JSON/SSE API over the `runs/` folders, and `frontend/` is a static page that calls it.

```bash
swarm-api                                  # API on http://localhost:8765
python3 -m http.server 5173 -d frontend    # UI on http://localhost:5173
```

Every run, from the UI or the CLI, is logged to `runs/<time>_<agent>_<model>/`, and the summarizer writes its report there as `report.html`. See [`frontend/README.md`](frontend/README.md).

## Status

Early stage. In `agentkit`, the loop and `GitTool` are implemented and covered by tests. The text-protocol adapter, the summarizer agent and its tools, and the evals still have method signatures only, and their bodies raise `NotImplementedError`.

## License

See [LICENSE](LICENSE).
