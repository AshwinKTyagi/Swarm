"""Swarm API: a JSON/SSE backend for running agents and browsing their runs.

API only: it serves no frontend files (the UI lives in frontend/ and talks to
this over HTTP). Its data source is the RunLog folders under runs/:

    GET  /api/agents                 registered agents and their options
    GET  /api/models                 [models] tiers and the default model
    GET  /api/runs                   index of runs/*/meta.json, newest first
    POST /api/runs                   {agent, model, backend?, repo, options} -> {id}
    GET  /api/runs/<id>              that run's meta.json
    GET  /api/runs/<id>/events       SSE: one "message" per transcript line, then "status"
    GET  /api/runs/<id>/report       the run's report file

    swarm-api [--port 8765] [--runs-dir runs] [--cors-origin http://localhost:5173]
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from agentkit.config import REPO_ROOT, settings
from agentkit.models import make_model
from agentkit.models.base import Model
from agentkit.runlog import RunLog
from agents import registry

logger = logging.getLogger(__name__)

ModelFactory = Callable[[str, str], Model]  # (backend, name) -> Model
RUN_ID = re.compile(r"^[A-Za-z0-9._-]+$")
SSE_POLL_SECONDS = 0.25
SSE_KEEPALIVE_SECONDS = 15.0


class SwarmAPI:
    """State shared by request handlers: where runs live and the runs in flight."""

    def __init__(
        self,
        runs_dir: Path,
        cors_origin: str = "http://localhost:5173",
        model_factory: ModelFactory = make_model,
    ) -> None:
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.cors_origin = cors_origin
        self.model_factory = model_factory
        self.active: dict[str, tuple[threading.Thread, RunLog]] = {}
        self._lock = threading.Lock()

    # --- runs -----------------------------------------------------------------

    def run_dir(self, run_id: str) -> Path | None:
        """The folder for `run_id`, only if it is a direct child of runs_dir."""
        if not RUN_ID.match(run_id) or run_id in (".", ".."):
            return None
        path = self.runs_dir / run_id
        return path if (path / "meta.json").is_file() else None

    @staticmethod
    def read_meta(path: Path) -> dict[str, Any] | None:
        try:
            return json.loads((path / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None  # missing, or caught mid-write

    def report_path(self, path: Path, meta: dict[str, Any]) -> Path | None:
        # Older runs stored an absolute path; only the name inside the folder counts.
        name = meta.get("report")
        if not name:
            return None
        report = path / Path(str(name)).name
        return report if report.is_file() else None

    def index(self) -> list[dict[str, Any]]:
        runs = []
        for path in self.runs_dir.iterdir():
            meta = self.read_meta(path) if path.is_dir() else None
            if meta is None:
                continue
            runs.append({
                "id": path.name,
                "agent": meta.get("agent"),
                "model": meta.get("model"),
                "status": meta.get("status"),
                "started_at": meta.get("started_at"),
                "steps": meta.get("steps"),
                "total_seconds": meta.get("total_seconds"),
                "usage": meta.get("usage", {}),
                "request": (meta.get("settings") or {}).get("request"),
                "has_report": self.report_path(path, meta) is not None,
            })
        runs.sort(key=lambda r: r["started_at"] or "", reverse=True)
        return runs

    def start_run(self, body: dict[str, Any]) -> str:
        """Validate a run request, start it on a thread, and return its id.

        Raises ValueError (→ 400) for a bad request, before any folder is made.
        """
        try:
            spec = registry.get(str(body.get("agent", "")))
        except KeyError as e:
            raise ValueError(str(e.args[0])) from None
        model_name = str(body.get("model") or "").strip()
        if not model_name:
            raise ValueError("model is required")
        repo = Path(str(body.get("repo") or ".")).expanduser()
        if not repo.is_absolute():
            repo = REPO_ROOT / repo
        if not repo.is_dir():
            raise ValueError(f"repo {str(repo)!r} is not a directory")
        options = spec.coerce_options(body.get("options"))
        try:
            model = self.model_factory(str(body.get("backend") or ""), model_name)
        except Exception as e:
            raise ValueError(f"could not build model {model_name!r}: {e}") from e

        log = RunLog(self.runs_dir, agent=spec.name, model=model_name,
                     settings={"repo": str(repo.resolve()), **options})
        run_id = log.dir.name

        def work() -> None:
            try:
                registry.run_agent(spec, model, str(repo), options, log.dir, log)
            except BaseException:
                logger.exception("Run %s failed", run_id)
            finally:
                with self._lock:
                    self.active.pop(run_id, None)

        thread = threading.Thread(target=work, name=f"run-{run_id}", daemon=True)
        with self._lock:
            self.active[run_id] = (thread, log)
        thread.start()
        return run_id

    def interrupt_active(self) -> None:
        """On shutdown, mark runs still in flight as interrupted."""
        with self._lock:
            active = list(self.active.values())
        for _, log in active:
            try:
                log.finish()
            except Exception:
                logger.exception("Could not finish log %s", log.dir)


class Handler(BaseHTTPRequestHandler):
    server: "APIServer"
    protocol_version = "HTTP/1.1"

    @property
    def api(self) -> SwarmAPI:
        return self.server.api

    def log_message(self, format: str, *args: Any) -> None:
        logger.debug("%s - %s", self.address_string(), format % args)

    # --- responses ------------------------------------------------------------

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", self.api.cors_origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Vary", "Origin")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    # --- routing --------------------------------------------------------------

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            if parts == ["api", "agents"]:
                return self._json([s.describe() for s in registry.all_specs()])
            if parts == ["api", "models"]:
                return self._json(self._models())
            if parts == ["api", "runs"]:
                return self._json(self.api.index())
            if len(parts) >= 3 and parts[:2] == ["api", "runs"]:
                path = self.api.run_dir(parts[2])
                if path is None:
                    return self._error(404, "no such run")
                rest = parts[3:]
                if rest == []:
                    meta = self.api.read_meta(path)
                    return self._json({"id": path.name, **(meta or {})})
                if rest == ["events"]:
                    return self._events(path)
                if rest == ["report"]:
                    return self._report(path)
            self._error(404, "not found")
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            logger.exception("GET %s failed", self.path)
            self._error(500, f"{type(e).__name__}: {e}")

    def do_POST(self) -> None:
        if urlparse(self.path).path.rstrip("/") != "/api/runs":
            return self._error(404, "not found")
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
            run_id = self.api.start_run(body)
        except (ValueError, json.JSONDecodeError) as e:
            return self._error(400, str(e))
        except Exception as e:
            logger.exception("POST /api/runs failed")
            return self._error(500, f"{type(e).__name__}: {e}")
        self._json({"id": run_id}, 201)

    # --- endpoints ------------------------------------------------------------

    @staticmethod
    def _models() -> dict[str, Any]:
        cfg = settings()
        return {
            "tiers": {tier: list(names) for tier, names in cfg.get("models", {}).items()},
            "default": cfg.get("model", {}).get("name") or None,
        }

    def _report(self, path: Path) -> None:
        meta = self.api.read_meta(path) or {}
        report = self.api.report_path(path, meta)
        if report is None:
            return self._error(404, "this run has no report")
        kind = "text/markdown" if report.suffix.lower() == ".md" else "text/html"
        self._send(200, report.read_bytes(), f"{kind}; charset=utf-8")

    def _events(self, path: Path) -> None:
        """Tail transcript.jsonl as SSE until the run is no longer running."""
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def send(event: str, data: str) -> None:
            self.wfile.write(f"event: {event}\ndata: {data}\n\n".encode("utf-8"))
            self.wfile.flush()

        transcript = path / "transcript.jsonl"
        offset, buffer, last_write = 0, b"", time.monotonic()
        while True:
            # Read status before the file, so lines written just before the run
            # finished are always sent before the final status event.
            meta = self.api.read_meta(path) or {}
            done = meta.get("status") not in (None, "running")
            if transcript.exists():
                with transcript.open("rb") as f:
                    f.seek(offset)
                    chunk = f.read()
                offset += len(chunk)
                buffer += chunk
                *lines, buffer = buffer.split(b"\n")
                for line in lines:
                    if line.strip():
                        send("message", line.decode("utf-8"))
                        last_write = time.monotonic()
            if done:
                send("status", json.dumps({"id": path.name, **meta}, default=str))
                return
            if time.monotonic() - last_write > SSE_KEEPALIVE_SECONDS:
                self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
                last_write = time.monotonic()
            time.sleep(SSE_POLL_SECONDS)


class APIServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], api: SwarmAPI) -> None:
        self.api = api
        super().__init__(address, Handler)


def make_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    runs_dir: str | Path = REPO_ROOT / "runs",
    cors_origin: str = "http://localhost:5173",
    model_factory: ModelFactory = make_model,
) -> APIServer:
    return APIServer((host, port), SwarmAPI(Path(runs_dir), cors_origin, model_factory))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="swarm-api", description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--runs-dir", default=str(REPO_ROOT / "runs"),
                        help="where run log folders live (default: runs/ in this repo)")
    parser.add_argument("--cors-origin", default="http://localhost:5173",
                        help="origin the frontend is served from ('*' for any)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    server = make_server(args.host, args.port, args.runs_dir, args.cors_origin)
    print(f"Swarm API on http://{args.host}:{server.server_port} "
          f"(runs: {server.api.runs_dir}, CORS: {args.cors_origin})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.api.interrupt_active()
        server.server_close()


if __name__ == "__main__":
    main()
