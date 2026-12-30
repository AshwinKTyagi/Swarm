"""Tests for the Swarm API server, with a dummy agent and a fake model.

Run from the repo root with:
    python3 -m pytest tests/test_api.py
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agentkit.core.loop import AgentLoop
from agentkit.core.types import Message, ModelResponse, ToolCall, ToolSpec
from agentkit.models.base import Capabilities
from agents import registry
from agents.registry import AgentSpec, Option
from server.api import make_server

ORIGIN = "http://localhost:5173"


class FakeModel:
    capabilities = Capabilities(native_tool_calling=True)

    def __init__(self, name: str) -> None:
        self.name = name
        self._script = iter([
            Message("assistant", "", [ToolCall("1", "write", {"text": "hello"})]),
            Message("assistant", "All done."),
        ])

    def complete(self, messages, tools=None) -> ModelResponse:
        return ModelResponse(next(self._script), usage={"input_tokens": 5, "output_tokens": 1})


def dummy_run(model, repo, options, out_dir: Path, log):
    def write(text: str) -> str:
        (out_dir / "report.html").write_text(f"<p>{text} x{options['times']}</p>")
        return "written"
    spec = ToolSpec("write", "Write the report.", {"type": "object"})
    loop = AgentLoop(model, {"write": (spec, write)}, "sys", max_steps=5,
                     on_message=log.on_message if log else None,
                     on_response=log.on_response if log else None)
    return loop.run(options["request"] or "go")


@pytest.fixture
def api(tmp_path):
    spec = registry.register(AgentSpec(
        "dummy", "A test agent.", run=dummy_run, report_name="report.html",
        options=[Option("request", "Request", "textarea"), Option("times", "Times", "int", 2)],
    ))
    server = make_server(port=0, runs_dir=tmp_path, cors_origin=ORIGIN,
                         model_factory=lambda backend, name: FakeModel(name))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", tmp_path
    server.shutdown()
    server.server_close()
    registry.unregister(spec.name)


def request(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Origin": ORIGIN})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def get_json(url):
    status, _, body = request(url)
    assert status == 200, body
    return json.loads(body)


def read_events(url) -> list[tuple[str, dict]]:
    events, event = [], None
    with urllib.request.urlopen(url, timeout=10) as res:
        for raw in res:
            line = raw.decode().rstrip("\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                events.append((event, json.loads(line[6:])))
    return events


def start(base, **body):
    payload = {"agent": "dummy", "model": "fake", "repo": ".", "options": {}, **body}
    status, _, raw = request(f"{base}/api/runs", "POST", payload)
    return status, json.loads(raw)


class TestCatalog:
    def test_agents(self, api):
        base, _ = api
        agents = {a["name"]: a for a in get_json(f"{base}/api/agents")}
        assert "summarizer" in agents
        assert [o["name"] for o in agents["dummy"]["options"]] == ["request", "times"]

    def test_models(self, api):
        base, _ = api
        models = get_json(f"{base}/api/models")
        assert set(models["tiers"]) == {"small", "large"}
        assert models["default"]


class TestCors:
    def test_preflight(self, api):
        base, _ = api
        status, headers, _ = request(f"{base}/api/runs", "OPTIONS")
        assert status == 204
        assert headers["Access-Control-Allow-Origin"] == ORIGIN

    def test_header_on_json(self, api):
        base, _ = api
        _, headers, _ = request(f"{base}/api/runs")
        assert headers["Access-Control-Allow-Origin"] == ORIGIN


class TestRuns:
    def test_run_streams_and_is_indexed(self, api):
        base, runs_dir = api
        status, body = start(base, options={"request": "do it", "times": "3"})
        assert status == 201
        run_id = body["id"]

        events = read_events(f"{base}/api/runs/{run_id}/events")
        kinds = [k for k, _ in events]
        assert kinds[-1] == "status" and kinds.count("status") == 1
        messages = [d for k, d in events if k == "message"]
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "assistant"]
        assert events[-1][1]["status"] == "finished"

        runs = get_json(f"{base}/api/runs")
        assert runs[0]["id"] == run_id and runs[0]["has_report"]
        assert runs[0]["request"] == "do it"

        status, headers, page = request(f"{base}/api/runs/{run_id}/report")
        assert status == 200 and headers["Content-Type"].startswith("text/html")
        assert page == b"<p>hello x3</p>"

        meta = get_json(f"{base}/api/runs/{run_id}")
        assert meta["settings"]["times"] == 3

    def test_finished_run_replays(self, api):
        base, _ = api
        _, body = start(base)
        read_events(f"{base}/api/runs/{body['id']}/events")
        again = read_events(f"{base}/api/runs/{body['id']}/events")
        assert sum(k == "message" for k, _ in again) == 5

    @pytest.mark.parametrize("payload, needle", [
        ({"agent": "nope"}, "Unknown agent"),
        ({"model": ""}, "model is required"),
        ({"repo": "/definitely/not/here"}, "not a directory"),
        ({"options": {"bogus": 1}}, "Unknown option"),
    ])
    def test_bad_requests(self, api, payload, needle):
        base, runs_dir = api
        status, body = start(base, **payload)
        assert status == 400 and needle in body["error"]
        assert not any(runs_dir.iterdir())

    @pytest.mark.parametrize("run_id", ["..", "nope", "..%2F..%2Fetc"])
    def test_unknown_or_escaping_ids_404(self, api, run_id):
        base, _ = api
        for suffix in ("", "/events", "/report"):
            status, _, _ = request(f"{base}/api/runs/{run_id}{suffix}")
            assert status == 404
