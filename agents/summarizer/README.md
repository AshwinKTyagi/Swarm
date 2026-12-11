# Summarizer Agent

Looks at what changed in a repository since a reference point (the "benchmark") and writes a short summary of each changed file, plus some metadata.

The benchmark defaults to the last commit and can be configured. The git history tools help choose a valid point in time to summarize from.

The loop, model layer and `GitTool` come from [`agentkit`](../../agentkit/). This folder holds only what is specific to the summarizer.

## Status

| Component | File | State |
|-----------|------|-------|
| Agent factory and CLI | `agent.py` | Skeleton |
| Benchmark selection / history tools | `tools/tools.py` | Skeleton |
| Tool aggregator (`build_tools`) | `tools/tools.py` | Done |
| Change report rendering | `tools/visualize.py` | Done |
| System prompt | `prompts/system.md` | TODO |
| Evals | [`evals/summarizer/`](../../evals/summarizer/) | Skeleton |

"Skeleton" means the signatures exist but every body raises `NotImplementedError`.

## How it works (planned)

1. `SummarizerAgent` (`agent.py`) is built with a `Model`, a repo path and an output path.
2. It wires the model, its tools (`agentkit.tools.git.GitTool` plus this agent's `tools.py`) and `prompts/system.md` into an `agentkit` `AgentLoop`.
3. The loop sends the conversation to the model, runs any tools the model asks for, feeds the results back, and repeats until the model finishes or `max_steps` (default 10) is reached.
4. The model uses the git history tools to pick a valid benchmark: the last commit unless one is configured.
5. It inspects the diff from the benchmark to now with `GitTool` and the history tools, then returns its summary for each file. The visualize functions in `tools.py` render that summary as a report.

The run returns a `RunResult` holding the output, a `StopReason` (`finished`, `max_steps` or `error`) and the final `AgentState`.

## Layout

```
agents/summarizer/
├── agent.py           # SummarizerAgent factory + CLI entrypoint
├── prompts/
│   └── system.md      # System prompt
└── tools/
    ├── tools.py       # git history: find_last_benchmark, get_commits_since, get_diff_stats
    └── visualize.py   # change report from data the agent gathers: file_history,
                       #   render_report (HTML or .md); run it for an example
```

Settings for this agent go under `[agents.summarizer]` in [`config/settings.toml`](../../config/settings.toml).
