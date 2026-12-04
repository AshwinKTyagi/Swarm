# Swarm

A multi-agent system (MAS) that can attach to any project. Each agent is a self-contained helper that works on a project alongside you.

Agents act as "shells" that a model drives to act on the project. Each agent lives in its own package with its own loop, model adapters, tools, prompts and evals, so any model can power it, open source or otherwise. For now the user picks the model. Later, a controller agent will be able to change it.

## Agents

| Agent | Status | Purpose |
|-------|--------|---------|
| [`summarizer_agent`](summarizer_agent/) | In progress: `GitTool` implemented and tested, everything else is a skeleton | Summarizes the code changed since a benchmark point in history (the last commit by default, configurable), file by file, with metadata. |

See each agent's own README for details.

## Shared design

Every agent follows the same structure:

- **Loop** (`core/loop.py`): call the model, run the tools it requests, repeat until it finishes or hits the step limit.
- **Model layer** (`models/`): every backend implements the `Model` protocol and declares a `Capabilities` profile. Models without native tool calling are wrapped in `TextProtocolModel`, which puts the tool specs in the prompt and parses a JSON reply back into tool calls. This lets the same loop run on any raw completion endpoint.
- **Tools** (`tools/`): narrowly scoped and safe by default. For example, the summarizer can only run read-only git commands.
- **Prompts and evals** (`prompts/`, `evals/`): live with the agent they belong to.

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pytest

# run all tests from the repo root
python3 -m pytest
```

## Status

Early stage. The summarizer agent's `GitTool` is implemented and covered by tests. The loop, model adapters, other tools and evals still have method signatures only, and their bodies raise `NotImplementedError`.

## License

See [LICENSE](LICENSE).
