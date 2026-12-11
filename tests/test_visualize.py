"""Tests for the summarizer's change-report rendering.

Run from the repo root with:
    python3 -m pytest tests/test_visualize.py
"""
import subprocess
from pathlib import Path

import pytest

from agents.summarizer.tools.tools import build_tools
from agents.summarizer.tools.visualize import REPORT_TOOL_SPECS, ReportBuilder, main

COMMIT = {"sha": "abc1234def", "subject": "Fix <thing>", "date": "2026-12-09T20:15:00", "author": "dev"}


@pytest.fixture
def builder(tmp_path: Path) -> ReportBuilder:
    return ReportBuilder(str(tmp_path / "report.html"))


def test_file_history_records_and_replaces(builder: ReportBuilder):
    assert "1 file(s), +3 −1" in builder.file_history("a.py", 3, 1, "first")
    assert "2 file(s), +13 −1" in builder.file_history("b.py", 10, 0, "second", [COMMIT])
    builder.file_history("a.py", 5, 5, "replaced")
    r = builder.report
    assert len(r.files) == 2 and r.files["a.py"].summary == "replaced"
    assert (r.total_additions, r.total_deletions, r.commit_count) == (15, 5, 1)


def test_file_history_rejects_negative_counts(builder: ReportBuilder):
    with pytest.raises(ValueError):
        builder.file_history("a.py", -1, 0, "x")


def test_render_html(builder: ReportBuilder):
    builder.file_history("src/small.py", 1, 0, "Tiny.")
    builder.file_history("src/big.py", 40, 2, "Added <b>parser</b>.", [COMMIT], renamed_from="big.py")
    msg = builder.render_report("Folder overview.", period="since yesterday 18:00", scope="src")
    assert "2 file(s)" in msg

    page = Path(builder.out_path).read_text()
    assert page.startswith("<!DOCTYPE html>")
    assert "<title>Changes to src since yesterday 18:00</title>" in page
    assert "Added &lt;b&gt;parser&lt;/b&gt;." in page
    assert "Fix &lt;thing&gt;" in page and "2026-12-09 20:15" in page
    assert "Renamed from <code>big.py</code>" in page
    assert page.index("src/big.py") < page.index("src/small.py")  # most changed first


def test_render_empty(builder: ReportBuilder):
    builder.render_report("Nothing changed.")
    page = Path(builder.out_path).read_text()
    assert "No changes recorded." in page and "Changes to the repository" in page


def test_render_markdown(tmp_path: Path):
    b = ReportBuilder(str(tmp_path / "r.md"))
    b.file_history("src/a.py", 2, 1, "Small fix.", [COMMIT])
    b.render_report("Overview.", period="last week", title="Weekly changes")
    md = (tmp_path / "r.md").read_text()
    assert md.startswith("# Weekly changes")
    assert "### `src/a.py` (+2 −1)" in md
    assert "- `abc1234` 2026-12-09 20:15 Fix <thing> (dev)" in md


def test_build_tools(tmp_path: Path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    out = tmp_path / "out" / "report.md"
    tools = build_tools(str(tmp_path), str(out))
    assert set(tools) == {"git"} | {s.name for s in REPORT_TOOL_SPECS}
    for name, (spec, fn) in tools.items():
        assert spec.name == name and callable(fn)

    # The report tools share one builder, as in an agent run.
    tools["file_history"][1](file_name="a.py", line_additions=1, line_deletions=0, summary="New.")
    tools["render_report"][1](overall_summary="One file.")
    assert "New." in out.read_text()


def test_main_example(tmp_path: Path, capsys):
    main(["--out", str(tmp_path / "ex.html")])
    assert "7 file(s)" in capsys.readouterr().out
    assert "agentkit/models/claude_model.py" in (tmp_path / "ex.html").read_text()
