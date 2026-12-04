# Summarizer Agent

Looks at what changed in a repository since a reference point (the "benchmark") and writes a short summary of each changed file, plus some metadata.

The benchmark defaults to the last commit and can be configured. The git history tools help choose a valid point in time to summarize from.

## Status

| Component | File | State |
|-----------|------|-------|
| Safe git command runner | `tools/git_tool.py` | Implemented, tested |
| Agent wiring and CLI | `agent.py` | Skeleton |
| Agent loop | `core/loop.py` | Skeleton |
| Shared types | `core/types.py` | Done (data classes only) |
| Model protocol | `models/base.py` | Done (interface only) |
| Text-protocol fallback | `models/text_protocol.py` | Skeleton |
| Benchmark selection / history tools | `tools/git_history.py` | Skeleton |
| Report rendering | `tools/visualize.py` | Skeleton |
| System prompt | `prompts/system.md` | TODO |
| Evals | `evals/run_evals.py` | Skeleton |

"Skeleton" means the signatures exist but every body raises `NotImplementedError`.

## How it works (planned)

1. `SummarizerAgent` (`agent.py`) is built with a `Model`, a repo path and an output path.
2. It wires the model, its tools and the system prompt into an `AgentLoop`.
3. The loop sends the conversation to the model, runs any tools the model asks for, feeds the results back, and repeats until the model finishes or `max_steps` (default 10) is reached.
4. The model uses the git history tools to pick a valid benchmark: the last commit unless one is configured.
5. It inspects the diff from the benchmark to now with `GitTool` and the history tools, then returns its summary for each file. `visualize.py` renders that summary as a report.

The run returns a `RunResult` holding the output, a `StopReason` (`finished`, `max_steps` or `error`) and the final `AgentState`.

## Layout

```
summarizer_agent/
├── agent.py              # SummarizerAgent + CLI entrypoint
├── core/
│   ├── loop.py           # AgentLoop: model call -> tool execution -> repeat
│   └── types.py          # Message, ToolSpec, ToolCall, ToolResult, ModelResponse, AgentState, RunResult
├── models/
│   ├── base.py           # Model protocol + Capabilities profile
│   └── text_protocol.py  # JSON-in-prompt adapter for models without native tool calling
├── tools/
│   ├── git_tool.py       # GitTool: allowlisted, read-only git runner
│   ├── test_git_tool.py  # Tests for GitTool
│   ├── git_history.py    # choose the benchmark: find_last_benchmark, get_commits_since, get_diff_stats
│   └── visualize.py      # build_summary_data, render_report
├── prompts/
│   └── system.md         # System prompt
└── evals/
    └── run_evals.py      # Eval harness
```

## Models

Any backend that implements the `Model` protocol works:

```python
class Model(Protocol):
    name: str
    @property
    def capabilities(self) -> Capabilities: ...
    def complete(self, messages: list[Message], tools: list[ToolSpec] | None = None) -> ModelResponse: ...
```

`Capabilities` declares what the backend supports natively: tool calling, JSON mode, vision, streaming, and context and output token limits.

For a model that only offers a plain `prompt -> text` endpoint, wrap it in `TextProtocolModel`:

```python
from summarizer_agent.models.text_protocol import TextProtocolModel

model = TextProtocolModel(name="my-local-model", complete_fn=my_completion_fn)
```

The adapter writes the tool descriptions and the required JSON reply format into the prompt, then pulls the first JSON object out of the reply and turns it into tool calls or a final answer.

## GitTool

`GitTool` lets the model run git commands against the target repo without being able to change anything.

```python
from summarizer_agent.tools.git_tool import GitTool

tool = GitTool("/path/to/repo")
tool.run("log --oneline -n 5")
tool.run("git show HEAD --stat")   # a leading "git" is stripped
tool.run("push origin main")       # -> "ERROR: Subcommand 'push' is not allowed. ..."
```

The path has to be the repository root, meaning it contains `.git`. Otherwise the constructor raises `ValueError`.

### Safety rules

- **Read-only subcommands only:** `log`, `show`, `diff`, `blame`, `shortlog`, `rev-list`, `rev-parse`, `ls-files`, `ls-tree`, `cat-file`, `for-each-ref`, `describe`, `grep`, `merge-base`, `name-rev`. The subcommand must be the first token, so global options like `-c` are rejected.
- **Blocked flags:** `--output`, `-O` / `--open-files-in-pager`, `--ext-diff` and `--textconv`, because they can write files or run programs. Anything after `--` is treated as a path, not a flag.
- **No shell:** arguments are split with `shlex` and passed straight to `subprocess`, so `;`, `|` and similar characters are never interpreted.
- **Hardened invocation:** runs with `--no-pager`, `core.pager=cat` and `core.fsmonitor=false` (so repo config can't start a hook program), uses `-C <repo>` regardless of the current directory, and sets no stdin, `GIT_TERMINAL_PROMPT=0` and a minimal `PATH`.
- **Bounded:** times out after 20 seconds and truncates output past 8,000 characters. Both messages tell the model to narrow its query.

### Return values

`run()` always returns a string, so the model can read the result and try again:

| Situation | Returns |
|-----------|---------|
| Success | stdout, truncated if long |
| Empty output | `(no output)` |
| Rejected by validation | `ERROR: <reason>` |
| git exited non-zero | `ERROR (exit N): <stderr>` |
| Timeout | `ERROR: timed out after 20s. ...` |
| Unparseable quoting | `Couldn't parse arguments: ...` |

To try it quickly against a repo:

```bash
python3 -m summarizer_agent.tools.git_tool /path/to/repo
```

## Tests

From the repo root:

```bash
python3 -m pytest summarizer_agent/tools/test_git_tool.py
```

The tests build a temporary git repo for each case. They cover validation, rejection paths (including that nothing gets written or executed), real git execution, truncation, and subprocess failure modes.
