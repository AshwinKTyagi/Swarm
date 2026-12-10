# agentkit

The shared framework that every Swarm agent is built on. There is one copy, and agents import from it instead of carrying their own.

## Layout

```
agentkit/
├── core/
│   ├── loop.py           # AgentLoop: model call -> tool execution -> repeat
│   └── types.py          # Message, ToolSpec, ToolCall, ToolResult, ModelResponse, AgentState, RunResult
├── models/
│   ├── base.py           # Model protocol + Capabilities profile
│   ├── ollama_model.py   # OllamaModel: Ollama models with native tool calling
│   ├── claude_model.py   # ClaudeModel: Claude via the Anthropic API
│   └── text_protocol.py  # JSON-in-prompt adapter for models without native tool calling
└── tools/
    └── git.py            # GitTool: allowlisted, read-only git runner
```

| Component | File | State |
|-----------|------|-------|
| Agent loop | `core/loop.py` | Implemented, tested |
| Shared types | `core/types.py` | Done (data classes only) |
| Model protocol | `models/base.py` | Done (interface only) |
| Ollama backend | `models/ollama_model.py` | Implemented |
| Claude backend | `models/claude_model.py` | Skeleton |
| Text-protocol fallback | `models/text_protocol.py` | Skeleton |
| Safe git command runner | `tools/git.py` | Implemented, tested |

## Agent loop

`AgentLoop(model, tools, system_prompt, max_steps=10)` sends the conversation to the model, runs any tools the model asks for, feeds the results back, and repeats until the model replies without asking for tools or `max_steps` is reached.

`tools` maps each tool name to a `(ToolSpec, function)` pair. If a tool name is unknown or the tool raises an exception, the error goes back to the model as the tool's result, so the run keeps going.

`run(task)` returns a `RunResult` holding the output, a `StopReason` (`finished`, `max_steps` or `error`) and the final `AgentState`.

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
from agentkit.models.text_protocol import TextProtocolModel

model = TextProtocolModel(name="my-local-model", complete_fn=my_completion_fn)
```

The adapter writes the tool descriptions and the required JSON reply format into the prompt, then pulls the first JSON object out of the reply and turns it into tool calls or a final answer.

## GitTool

`GitTool` lets a model run git commands against a target repo without being able to change anything.

```python
from agentkit.tools.git import GitTool

tool = GitTool("/path/to/repo")
tool.run("log --oneline -n 5")
tool.run("git show HEAD --stat")   # a leading "git" is stripped
tool.run("push origin main")       # raises GitToolError("Subcommand 'push' is not allowed. ...")
```

The path has to be the repository root, meaning it contains `.git`. Otherwise the constructor raises `ValueError`.

### Safety rules

- **Read-only subcommands only:** `log`, `show`, `diff`, `blame`, `shortlog`, `rev-list`, `rev-parse`, `ls-files`, `ls-tree`, `cat-file`, `for-each-ref`, `describe`, `grep`, `merge-base`, `name-rev`. The subcommand must be the first token, so global options like `-c` are rejected.
- **Blocked flags:** `--output`, `-O` / `--open-files-in-pager`, `--ext-diff` and `--textconv`, because they can write files or run programs. Anything after `--` is treated as a path, not a flag.
- **No shell:** arguments are split with `shlex` and passed straight to `subprocess`, so `;`, `|` and similar characters are never interpreted.
- **Hardened invocation:** runs with `--no-pager`, `core.pager=cat` and `core.fsmonitor=false` (so repo config can't start a hook program), uses `-C <repo>` regardless of the current directory, and sets no stdin, `GIT_TERMINAL_PROMPT=0` and a minimal `PATH`.
- **Bounded:** times out after 20 seconds and truncates output past 8,000 characters. Both messages tell the model to narrow its query.

### Return values

`run()` returns the command's output on success and raises `GitToolError` on any failure. In an `AgentLoop`, the loop catches the exception and sends it back as an error tool result (`GitToolError: <message>`, with `is_error` set), so the model can read why and try again:

| Situation | Result |
|-----------|---------|
| Success | returns stdout, truncated if long |
| Empty output | returns `(no output)` |
| Rejected by validation | raises `GitToolError("<reason>")` |
| git exited non-zero | raises `GitToolError("git exited with code N: <stderr>")` |
| Timeout | raises `GitToolError("timed out after 20s. ...")` |
| Unparseable quoting | raises `GitToolError("Couldn't parse arguments: ...")` |

To try it quickly against a repo:

```bash
python3 -m agentkit.tools.git /path/to/repo
```

## Tests

Unit tests for agentkit live in the top-level [`tests/`](../tests/) folder. They use a scripted fake model and dummy tools, so no real model is needed:

```bash
python3 -m pytest
```
