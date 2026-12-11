"""Per-run log folder: the full conversation, every raw model response, and a summary.

    runs/<UTC time>_<agent>_<model>/
    ├── meta.json         # run settings, then the outcome, token totals and timing
    ├── transcript.jsonl  # one line per message, written as it joins the conversation
    └── responses.jsonl   # one line per model call: usage, seconds, raw provider response

transcript.jsonl and responses.jsonl are flushed line by line, so a crash or
Ctrl-C keeps everything up to that point and `tail -f` shows a run live.
responses.jsonl holds what Message drops, such as Claude's thinking blocks.

Use it as the AgentLoop observers:

    log = RunLog(REPO_ROOT / "runs", agent="summarizer", model=model.name, settings={...})
    loop = AgentLoop(..., on_message=log.on_message, on_response=log.on_response)
    log.finish(loop.run(task))
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core.types import Message, ModelResponse, RunResult


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _jsonable(raw: Any) -> Any:
    """A raw provider response as JSON data (pydantic models, dicts, else repr)."""
    if raw is None:
        return None
    dump = getattr(raw, "model_dump", None)
    if callable(dump):
        try:
            return dump(mode="json")
        except Exception:
            pass
    try:
        json.dumps(raw)
        return raw
    except TypeError:
        return repr(raw)


class RunLog:
    """Writes one run's log folder. Not reusable: make one per run."""

    def __init__(
        self,
        root: str | Path,
        agent: str,
        model: str,
        settings: dict[str, Any] | None = None,
    ) -> None:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{agent}_{model}")
        self.dir = self._unique_dir(Path(root) / f"{stamp}_{slug}")

        self._started = time.perf_counter()
        self._usage: dict[str, int] = {}
        self._model_seconds = 0.0
        self._messages = 0
        self.meta: dict[str, Any] = {
            "agent": agent,
            "model": model,
            "started_at": _now(),
            "status": "running",
            "settings": settings or {},
        }
        self._write_meta()

        # Line-buffered: each record is on disk as soon as it is written.
        self._transcript = open(self.dir / "transcript.jsonl", "a", encoding="utf-8", buffering=1)
        self._responses = open(self.dir / "responses.jsonl", "a", encoding="utf-8", buffering=1)

    @staticmethod
    def _unique_dir(path: Path) -> Path:
        candidate, n = path, 1
        while candidate.exists():
            n += 1
            candidate = path.with_name(f"{path.name}-{n}")
        candidate.mkdir(parents=True)
        return candidate

    # --- AgentLoop observers ------------------------------------------------

    def on_message(self, message: Message) -> None:
        record = {"index": self._messages, "time": _now(), **asdict(message)}
        self._messages += 1
        self._transcript.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def on_response(self, step: int, response: ModelResponse, seconds: float) -> None:
        for key, value in response.usage.items():
            self._usage[key] = self._usage.get(key, 0) + int(value or 0)
        self._model_seconds += seconds
        record = {
            "step": step,
            "time": _now(),
            "seconds": round(seconds, 3),
            "usage": response.usage,
            "raw": _jsonable(response.raw),
        }
        self._responses.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    # --- end of run -----------------------------------------------------------

    def finish(self, result: RunResult | None = None, **extra: Any) -> Path:
        """Close the files and write the outcome to meta.json; returns the folder.

        Call with no result if the run was interrupted. Extra keyword
        arguments (e.g. report="...") are added to meta.json.
        """
        self.meta.update(
            status=result.stop_reason.value if result else "interrupted",
            output=None if result is None else str(result.output),
            steps=None if result is None else result.state.step,
            messages=self._messages,
            usage=self._usage,
            model_seconds=round(self._model_seconds, 3),
            total_seconds=round(time.perf_counter() - self._started, 3),
            finished_at=_now(),
            **extra,
        )
        self._write_meta()
        self._transcript.close()
        self._responses.close()
        return self.dir

    def _write_meta(self) -> None:
        text = json.dumps(self.meta, indent=2, ensure_ascii=False, default=str)
        (self.dir / "meta.json").write_text(text + "\n", encoding="utf-8")
