# Swarm

A MAS that can attach to any project. Individual agents that can be used to help work on projects.

Each agent lives in its own package with its own loop, model adapters, tools, prompts and evals. Agents act as 'shells' for the models to act upon the project. Ideally, this should allow for the agent to make use of any model, open source or otherwise.
The chosen model will initially be defined by the user and eventually changeable by a controller agent.

### Summarizer Agent

The summarizer agent looks at the added code from the current code and the last commit(configurable). For each changed file, the agent will give a small summarization of the changes along with some other metadata. 

## Agents

| Agent | Status | Purpose |
|-------|--------|---------|
| [`summarizer_agent`](summarizer_agent/) | Skeleton | Reads the git history since the last benchmark and produces a visual summary. |

## Layout

```
summarizer_agent/
├── agent.py              # SummarizerAgent: wires model + tools + prompt into the loop; CLI entrypoint
├── core/
│   ├── loop.py           # AgentLoop: model call -> tool execution -> repeat until done
│   └── types.py          # Message, ToolSpec, ToolCall, ToolResult, ModelResponse, AgentState, RunResult
├── models/
│   ├── base.py           # Model protocol + Capabilities profile
│   └── text_protocol.py  # JSON-in-prompt fallback that wraps any raw text completion
├── tools/
│   ├── git_history.py    # find_last_benchmark, get_commits_since, get_diff_stats
│   └── visualize.py      # build_summary_data, render_report
├── prompts/
│   └── system.md         # System prompt
└── evals/
    └── run_evals.py      # Eval harness
```

### Model layer

Every backend implements the `Model` protocol (`models/base.py`) and declares a `Capabilities` profile (native tool calling, JSON mode, context size, …). Models without native tool calling are wrapped in `TextProtocolModel` (`models/text_protocol.py`), which renders the tool specs into the prompt and parses a JSON reply back into tool calls, so the loop works the same with any raw completion endpoint.

## Status

Skeleton only: method signatures are in place and every body raises `NotImplementedError`.
