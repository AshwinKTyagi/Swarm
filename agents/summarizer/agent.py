"""Summarizer agent: visual summary of git history since the last benchmark."""

from __future__ import annotations

from agentkit.core.loop import AgentLoop
from agentkit.core.types import RunResult
from agentkit.models.base import Model
from agentkit.runlog import RunLog

from .summarizer_prompts import build_system_prompt
from .tools.tools import build_tools


class SummarizerAgent:
    def __init__(self, model: Model, repo_path: str, out_path: str, max_steps: int = 10) -> None:
        self.model = model
        self.repo_path = repo_path
        self.out_path = out_path
        
        self.max_steps = max_steps
        self.prompts = build_system_prompt(model)
        

    def build_loop(self, log: RunLog | None = None) -> AgentLoop:
        """Wire the model, tools, and prompts into a loop; `log` records the run."""

        return AgentLoop(
            model=self.model,
            tools=build_tools(repo_path=self.repo_path, out_path=self.out_path),
            system_prompt=self.prompts,
            max_steps=self.max_steps,
            on_message=log.on_message if log else None,
            on_response=log.on_response if log else None,
        )

    def build_task(self, request: str | None, benchmark: str, scope: str | None) -> str:
        """The run's one user message: the request, or a default one, plus settings."""
        task = request or "Summarize every change from the benchmark to HEAD."
        task += f"\n\nDefault benchmark, if the request names no starting point: {benchmark}"
        if scope:
            task += f"\nScope: {scope}"
        return task

    def run(
        self,
        request: str | None = None,
        benchmark: str = "HEAD~1",
        scope: str | None = None,
        log: RunLog | None = None,
    ) -> RunResult:
        """Produce the visual summary report for one request.

        With a `log`, every message and model response is written to it as the
        run goes; the caller still calls `log.finish`.
        """
        return self.build_loop(log).run(self.build_task(request, benchmark, scope))
        


BACKENDS = ("claude", "ollama")


def make_model(backend: str, name: str) -> Model:
    """Build a model adapter; an empty backend is inferred from the model name."""
    backend = backend or ("claude" if name.startswith("claude") else "ollama")
    if backend == "claude":
        from agentkit.models.claude_model import ClaudeModel
        return ClaudeModel(name)
    if backend == "ollama":
        from agentkit.models.ollama_model import OllamaModel
        return OllamaModel(name)
    raise ValueError(f"Unknown backend {backend!r}; expected one of {BACKENDS}")


def print_transcript(result: RunResult) -> None:
    """Print every turn after the system prompt: replies, tool calls, tool results."""
    for m in result.state.messages[1:]:
        print(f"--- {m.role}{' (error)' if m.is_error else ''}")
        for tc in m.tool_calls:
            print(f"> {tc.name} {tc.arguments}")
        if m.content:
            print(m.content[:2000] + (" […]" if len(m.content) > 2000 else ""))


def main(argv: list[str] | None = None) -> None:
    """Run the summarizer on a repository.

        python -m agents.summarizer.agent                            # settings.toml defaults
        python -m agents.summarizer.agent "Summarize the latest changes to agentkit from a week ago"
        python -m agents.summarizer.agent --model qwen2.5:7b --benchmark HEAD~3
        python -m agents.summarizer.agent --scope agentkit --out report.md --open

    Each run is logged to runs/<time>_summarizer_<model>/ (see agentkit/runlog.py).
    """
    import argparse
    import logging
    import shutil
    import sys
    import tempfile
    import webbrowser
    from pathlib import Path

    from agentkit.config import REPO_ROOT, settings

    model_cfg = settings().get("model", {})
    agent_cfg = settings().get("agents", {}).get("summarizer", {})

    parser = argparse.ArgumentParser(
        prog="python -m agents.summarizer.agent",
        description="Summarize what changed in a git repository since a benchmark.",
    )
    parser.add_argument("request", nargs="?",
                        help="what to summarize, in plain words; "
                        "without one, summarizes everything since --benchmark")
    parser.add_argument("--model", default=model_cfg.get("name") or None,
                        required=not model_cfg.get("name"),
                        help="model id (default: [model].name in settings.toml)")
    parser.add_argument("--backend", choices=BACKENDS, default=model_cfg.get("backend") or "",
                        help="model backend (default: inferred from the model id)")
    parser.add_argument("--repo", default=".", help="repository to summarize (default: .)")
    parser.add_argument("--benchmark", default=agent_cfg.get("benchmark", "HEAD~1"),
                        help="start point when the request names none (default: settings.toml)")
    parser.add_argument("--scope", help="folder or file to limit the report to")
    parser.add_argument("--max-steps", type=int, default=agent_cfg.get("max_steps", 10),
                        help="model turns before giving up (default: settings.toml)")
    parser.add_argument("--out",
                        default=str(Path(tempfile.gettempdir()) / "swarm_summary.html"),
                        help="report path; .md writes Markdown (default: a temp .html file)")
    parser.add_argument("--open", action="store_true", help="open the report in a browser")
    parser.add_argument("-q", "--quiet", action="store_true", help="don't print the transcript")
    parser.add_argument("--log-dir", default=str(REPO_ROOT / "runs"),
                        help="where each run's log folder goes (default: runs/ in this repo)")
    parser.add_argument("--no-log", action="store_true", help="don't write a run log")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    # Remove a stale report so its presence afterwards means this run wrote it.
    out = Path(args.out)
    out.unlink(missing_ok=True)

    agent = SummarizerAgent(make_model(args.backend, args.model), args.repo, args.out,
                            max_steps=args.max_steps)
    log = None if args.no_log else RunLog(
        args.log_dir, agent="summarizer", model=args.model,
        settings={
            "request": args.request, "repo": str(Path(args.repo).resolve()),
            "benchmark": args.benchmark, "scope": args.scope,
            "max_steps": args.max_steps, "out": str(out),
        },
    )
    try:
        result = agent.run(args.request, benchmark=args.benchmark, scope=args.scope, log=log)
    except KeyboardInterrupt:
        if log:
            print(f"Interrupted. Log so far: {log.finish()}", file=sys.stderr)
        raise

    if log:
        # Keep a copy of the report next to the transcript that produced it.
        report = None
        if out.exists():
            report = shutil.copy2(out, log.dir / f"report{out.suffix}")
        log.finish(result, report=str(report) if report else None)

    if not args.quiet:
        print_transcript(result)
    print(f"=== {result.stop_reason.value} after {result.state.step} step(s)")
    print(result.output)
    if log:
        print(f"Log: {log.dir}")

    if not out.exists():
        print(f"No report was written to {out}.", file=sys.stderr)
        sys.exit(1)
    print(f"Report: {out}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())


if __name__ == "__main__":
    main()
