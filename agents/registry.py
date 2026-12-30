"""Registry of runnable agents, shared by the CLI and the API server.

Each agent package exposes a module-level `SPEC: AgentSpec` in
`agents/<name>/spec.py`; `discover()` imports every such module, so a new agent
shows up in the UI by adding that file:

    SPEC = AgentSpec(
        name="myagent",
        description="One line shown in the UI.",
        options=[Option("request", "Request", "textarea")],
        run=run,                 # (model, repo, options, out_dir, log) -> RunResult
        report_name="report.html",
    )

`run` wires `log` (if given) into its AgentLoop observers and writes any
output file into `out_dir` (the run's log folder), named `report_name`, so the
run index can find it. It does not call `log.finish`. `run_agent` drives a spec with an
optional RunLog and always finishes the log, even when the run raises.
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from agentkit.core.types import AgentState, RunResult, StopReason
from agentkit.models.base import Model
from agentkit.runlog import RunLog

OptionKind = Literal["text", "textarea", "int"]
RunFn = Callable[[Model, str, dict[str, Any], Path, "RunLog | None"], RunResult]


@dataclass
class Option:
    """One agent-specific input, rendered as a form field by the UI."""

    name: str
    label: str
    kind: OptionKind = "text"
    default: Any = None
    help: str = ""

    def coerce(self, value: Any) -> Any:
        """A raw value (e.g. from a form) as this option's type; blank → default."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return self.default
        if self.kind == "int":
            return int(value)
        return str(value)


@dataclass
class AgentSpec:
    name: str
    description: str
    run: RunFn
    options: list[Option] = field(default_factory=list)
    report_name: str | None = None

    def coerce_options(self, raw: dict[str, Any] | None) -> dict[str, Any]:
        """Every declared option, filled from `raw` or its default; unknown keys rejected."""
        raw = raw or {}
        unknown = set(raw) - {o.name for o in self.options}
        if unknown:
            raise ValueError(f"Unknown option(s) for {self.name}: {sorted(unknown)}")
        return {o.name: o.coerce(raw.get(o.name)) for o in self.options}

    def describe(self) -> dict[str, Any]:
        """JSON-able description for the UI (no callables)."""
        return {
            "name": self.name,
            "description": self.description,
            "options": [asdict(o) for o in self.options],
            "report_name": self.report_name,
        }


_REGISTRY: dict[str, AgentSpec] = {}
_discovered = False


def register(spec: AgentSpec) -> AgentSpec:
    if spec.name in _REGISTRY and _REGISTRY[spec.name] is not spec:
        raise ValueError(f"Agent {spec.name!r} is already registered")
    _REGISTRY[spec.name] = spec
    return spec


def unregister(name: str) -> None:
    _REGISTRY.pop(name, None)


def discover() -> None:
    """Import `agents/<name>/spec.py` for every agent package, once."""
    global _discovered
    if _discovered:
        return
    _discovered = True
    import agents
    for info in pkgutil.iter_modules(agents.__path__):
        if not info.ispkg:
            continue
        try:
            module = importlib.import_module(f"agents.{info.name}.spec")
        except ModuleNotFoundError as e:
            if e.name == f"agents.{info.name}.spec":
                continue  # a package without a spec isn't a runnable agent
            raise
        spec = getattr(module, "SPEC", None)
        if isinstance(spec, AgentSpec):
            register(spec)


def get(name: str) -> AgentSpec:
    discover()
    try:
        return _REGISTRY[name]
    except KeyError:
        raise KeyError(f"Unknown agent {name!r}; known: {sorted(_REGISTRY)}") from None


def all_specs() -> list[AgentSpec]:
    discover()
    return sorted(_REGISTRY.values(), key=lambda s: s.name)


def run_agent(
    spec: AgentSpec,
    model: Model,
    repo: str,
    options: dict[str, Any],
    out_dir: Path,
    log: RunLog | None = None,
) -> RunResult:
    """Run one agent and finish its log, recording the report if one was written.

    An exception from the agent becomes an ERROR result rather than escaping,
    so a log never stays "running". KeyboardInterrupt finishes the log as
    interrupted and re-raises.
    """
    try:
        result = spec.run(model, repo, options, out_dir, log)
    except KeyboardInterrupt:
        if log:
            log.finish()
        raise
    except Exception as e:
        result = RunResult(f"{type(e).__name__}: {e}", StopReason.ERROR, AgentState())
    if log:
        report = spec.report_name if spec.report_name and (out_dir / spec.report_name).exists() else None
        log.finish(result, report=report)
    return result
