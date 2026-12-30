"""Change-report rendering for the summarizer agent."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from agentkit.core.types import ToolSpec

# Most files drawn in the chart; the per-file sections always list every file.
CHART_MAX_FILES = 25


# --- data -------------------------------------------------------------------

@dataclass
class CommitRef:
    sha: str
    subject: str = ""
    date: str = ""  # as given; ISO 8601 is shortened for display
    author: str = ""

    @property
    def short_sha(self) -> str:
        return self.sha[:7]


@dataclass
class FileHistory:
    """Everything the report shows for one file."""

    file_name: str
    line_additions: int
    line_deletions: int
    summary: str
    commits: list[CommitRef] = field(default_factory=list)
    renamed_from: str | None = None

    @property
    def churn(self) -> int:
        return self.line_additions + self.line_deletions


@dataclass
class ChangeReport:
    title: str = ""
    overall_summary: str = ""
    scope: str | None = None   # folder or file the report covers; None = whole repo
    period: str | None = None  # free-text label, e.g. "since 2026-12-09 18:00"
    files: dict[str, FileHistory] = field(default_factory=dict)

    @property
    def total_additions(self) -> int:
        return sum(f.line_additions for f in self.files.values())

    @property
    def total_deletions(self) -> int:
        return sum(f.line_deletions for f in self.files.values())

    @property
    def commit_count(self) -> int:
        return len({c.sha for f in self.files.values() for c in f.commits})

    def files_by_churn(self) -> list[FileHistory]:
        return sorted(self.files.values(), key=lambda f: (-f.churn, f.file_name))


# --- rendering --------------------------------------------------------------

def _fmt_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


def _title(report: ChangeReport) -> str:
    if report.title:
        return report.title
    where = report.scope or "the repository"
    return f"Changes to {where}" + (f" {report.period}" if report.period else "")


def _counts(fh: FileHistory) -> str:
    return f"+{fh.line_additions} −{fh.line_deletions}"


def _anchor(name: str) -> str:
    return "f-" + re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")


def _paragraphs(text: str) -> str:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "".join(
        f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paras
    )


def _commit_detail(c: CommitRef) -> str:
    """Everything shown after the short sha: date, subject, author."""
    bits = [_fmt_date(c.date) if c.date else "", c.subject, f"({c.author})" if c.author else ""]
    return " ".join(b for b in bits if b)


_CSS = """
.viz-root {
  --surface-1: #ffffff; --surface-2: #f6f6f6; --border: #e2e2e2;
  --text-primary: #191919; --text-secondary: #666666;
  --added: #257de0; --deleted: #ec4647;
}
@media (prefers-color-scheme: dark) {
  .viz-root {
    color-scheme: dark;
    --surface-1: #191919; --surface-2: #222222; --border: #383838;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --added: #338ced; --deleted: #eb6263;
  }
}
* { box-sizing: border-box; }
body { margin: 0; }
.viz-root { background: var(--surface-1); color: var(--text-primary);
  font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  min-height: 100vh; padding: 32px 20px; }
main { max-width: 920px; margin: 0 auto; }
h1 { font-size: 24px; margin: 0 0 4px; }
h2 { font-size: 18px; margin: 32px 0 12px; }
.meta, .muted { color: var(--text-secondary); }
.meta { font-size: 13px; }
.stats { display: flex; flex-wrap: wrap; gap: 12px; margin: 20px 0; }
.stat { background: var(--surface-2); border-radius: 8px; padding: 10px 16px; min-width: 120px; }
.stat b { display: block; font-size: 22px; font-variant-numeric: tabular-nums; }
.stat span { font-size: 12px; color: var(--text-secondary); }
.summary p { margin: 0 0 10px; }
.legend { display: flex; gap: 16px; font-size: 12px; color: var(--text-secondary); margin-bottom: 8px; }
.sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }
.chart { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr) auto; gap: 2px 12px; align-items: center; }
.row { display: contents; color: inherit; text-decoration: none; }
.row > * { padding: 4px 0; }
.row:hover > * { background: var(--surface-2); }
.fname { font: 12px ui-monospace, Menlo, monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar { display: flex; gap: 2px; height: 22px; padding: 5px 0; }
.bar i { display: block; height: 12px; }
.bar .a { background: var(--added); border-radius: 0 4px 4px 0; }
.bar .d { background: var(--deleted); border-radius: 0 4px 4px 0; }
.bar .a:has(+ .d) { border-radius: 0; }
.num { font-size: 12px; font-variant-numeric: tabular-nums; text-align: right; color: var(--text-secondary); white-space: nowrap; }
.file { border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; margin-bottom: 12px; }
.file h3 { font: 600 14px ui-monospace, Menlo, monospace; margin: 0; word-break: break-all; }
.file .num { text-align: left; margin: 2px 0 8px; }
.file p { margin: 0 0 8px; }
.file ul { margin: 6px 0 0; padding-left: 18px; font-size: 13px; color: var(--text-secondary); }
code { font: 12px ui-monospace, Menlo, monospace; }
"""


def render_html(report: ChangeReport) -> str:
    title = _title(report)
    files = report.files_by_churn()
    e = html.escape

    stats = [(len(files), "files changed")]
    if report.commit_count:
        stats.append((report.commit_count, "commits"))
    stats += [(f"+{report.total_additions}", "lines added"),
              (f"−{report.total_deletions}", "lines removed")]
    stats_html = "".join(f'<div class="stat"><b>{v}</b><span>{k}</span></div>' for v, k in stats)

    meta = []
    if report.scope:
        meta.append(f"Scope: <code>{e(report.scope)}</code>")
    if report.period:
        meta.append(e(report.period))

    parts = [f"<h1>{e(title)}</h1>"]
    if meta:
        parts.append(f'<div class="meta">{" · ".join(meta)}</div>')
    parts.append(f'<div class="stats">{stats_html}</div>')
    if report.overall_summary.strip():
        parts += ["<h2>Summary</h2>", f'<div class="summary">{_paragraphs(report.overall_summary)}</div>']

    if not files:
        parts.append('<p class="muted">No changes recorded.</p>')
    else:
        shown = files[:CHART_MAX_FILES]
        scale = max(f.churn for f in shown) or 1
        rows = []
        for fh in shown:
            a = 100 * fh.line_additions / scale
            d = 100 * fh.line_deletions / scale
            bars = (f'<i class="a" style="width:{a:.2f}%"></i>' if fh.line_additions else "") + (
                f'<i class="d" style="width:{d:.2f}%"></i>' if fh.line_deletions else ""
            )
            tip = f"{fh.file_name}: {fh.line_additions} added, {fh.line_deletions} removed"
            if fh.commits:
                tip += f", {len(fh.commits)} commit(s)"
            rows.append(
                f'<a class="row" href="#{_anchor(fh.file_name)}" title="{e(tip)}">'
                f'<span class="fname">{e(fh.file_name)}</span>'
                f'<span class="bar">{bars}</span>'
                f'<span class="num">{e(_counts(fh))}</span></a>'
            )
        parts += [
            "<h2>Lines changed per file</h2>",
            '<div class="legend"><span><i class="sw" style="background:var(--added)"></i>Lines added</span>'
            '<span><i class="sw" style="background:var(--deleted)"></i>Lines removed</span></div>',
            f'<div class="chart">{"".join(rows)}</div>',
        ]
        if len(files) > len(shown):
            parts.append(f'<p class="muted">{len(files) - len(shown)} smaller file(s) not charted; '
                         "all files are listed below.</p>")

        parts.append("<h2>Files</h2>")
        for fh in files:
            counts = _counts(fh) + (f" · {len(fh.commits)} commit(s)" if fh.commits else "")
            renamed = (f'<div class="muted">Renamed from <code>{e(fh.renamed_from)}</code></div>'
                       if fh.renamed_from else "")
            summary = _paragraphs(fh.summary) if fh.summary.strip() else '<p class="muted">No summary.</p>'
            commits = "".join(f"<li><code>{e(c.short_sha)}</code> {e(_commit_detail(c))}</li>"
                              for c in fh.commits)
            parts.append(
                f'<section class="file" id="{_anchor(fh.file_name)}">'
                f'<h3>{e(fh.file_name)}</h3><div class="num">{e(counts)}</div>'
                f"{renamed}{summary}" + (f"<ul>{commits}</ul>" if commits else "") + "</section>"
            )

    return (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        f"<title>{e(title)}</title><style>{_CSS}</style></head>"
        f'<body><div class="viz-root"><main>{"".join(parts)}</main></div></body></html>\n'
    )


def render_markdown(report: ChangeReport) -> str:
    files = report.files_by_churn()
    lines = [f"# {_title(report)}", ""]
    if report.scope:
        lines.append(f"Scope: `{report.scope}`  ")
    totals = f"{len(files)} files changed"
    if report.commit_count:
        totals += f", {report.commit_count} commits"
    totals += f", +{report.total_additions} −{report.total_deletions}"
    lines += [totals + (f" ({report.period})" if report.period else ""), ""]
    if report.overall_summary.strip():
        lines += ["## Summary", "", report.overall_summary.strip(), ""]
    if not files:
        lines.append("_No changes recorded._")
        return "\n".join(lines)
    lines += ["## Files", ""]
    for fh in files:
        lines.append(f"### `{fh.file_name}` ({_counts(fh)})")
        if fh.renamed_from:
            lines.append(f"Renamed from `{fh.renamed_from}`")
        lines += ["", fh.summary.strip() or "_No summary._", ""]
        lines += [f"- `{c.short_sha}` {_commit_detail(c)}" for c in fh.commits]
        lines.append("")
    return "\n".join(lines)


def render_report(report: ChangeReport, out_path: str) -> str:
    """Write the report to `out_path` (.md → Markdown, else HTML); return the path."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_markdown(report) if path.suffix.lower() == ".md" else render_html(report)
    path.write_text(text, encoding="utf-8")
    return str(path)


# --- tool specs --------------------------------------------------------------
# Paired with ReportBuilder's methods by agents/summarizer/tools/tools.py.

FILE_HISTORY_SPEC = ToolSpec(
    "file_history",
    "Add one changed file to the report. Get the numbers and the commits from "
    "git for the period the user asked about (e.g. 'log --numstat --since=...'); "
    "write the summary yourself from the diff. Call once per file; calling "
    "again with the same file_name replaces that entry.",
    {
        "type": "object",
        "properties": {
            "file_name": {"type": "string", "description": "Path relative to the repo root."},
            "line_additions": {"type": "integer", "minimum": 0},
            "line_deletions": {"type": "integer", "minimum": 0},
            "summary": {
                "type": "string",
                "description": "1-3 plain sentences on what changed in this file and why.",
            },
            "commits": {
                "type": "array",
                "description": "Optional: commits that touched the file, oldest first.",
                "items": {
                    "type": "object",
                    "properties": {
                        "sha": {"type": "string"},
                        "subject": {"type": "string"},
                        "date": {"type": "string", "description": "ISO 8601"},
                        "author": {"type": "string"},
                    },
                    "required": ["sha"],
                },
            },
            "renamed_from": {
                "type": "string",
                "description": "Optional: the file's old path if it was renamed in the period.",
            },
        },
        "required": ["file_name", "line_additions", "line_deletions", "summary"],
    },
)

RENDER_REPORT_SPEC = ToolSpec(
    "render_report",
    "Write the report once every changed file has been added with file_history. "
    "Give a short overall summary of the changes; for a folder, summarize the "
    "folder as a whole.",
    {
        "type": "object",
        "properties": {
            "overall_summary": {"type": "string"},
            "period": {
                "type": "string",
                "description": "Label for the time range covered, e.g. "
                "'since 2026-12-09 18:00' or 'Nov 10 – Dec 10, 2026'.",
            },
            "scope": {
                "type": "string",
                "description": "Folder or file the report covers; omit for the whole repo.",
            },
            "title": {
                "type": "string",
                "description": "Optional; defaults to 'Changes to <scope> <period>'.",
            },
        },
        "required": ["overall_summary"],
    },
)

REPORT_TOOL_SPECS = [FILE_HISTORY_SPEC, RENDER_REPORT_SPEC]


# --- tools for the agent loop ----------------------------------------------

class ReportBuilder:
    """Holds one report across tool calls and exposes the report tools."""

    def __init__(self, out_path: str, extra_out_paths: tuple[str, ...] = ()) -> None:
        self.out_path = out_path
        # Further copies, each rendered by its own suffix (.md → Markdown).
        self.extra_out_paths = tuple(extra_out_paths)
        self.report = ChangeReport()

    def file_history(
        self,
        file_name: str,
        line_additions: int,
        line_deletions: int,
        summary: str,
        commits: list[dict[str, Any]] | None = None,
        renamed_from: str | None = None,
    ) -> str:
        added, deleted = int(line_additions), int(line_deletions)
        if added < 0 or deleted < 0:
            raise ValueError("line_additions and line_deletions must be 0 or more.")
        refs = [
            CommitRef(str(c["sha"]), c.get("subject", ""), c.get("date", ""), c.get("author", ""))
            for c in (commits or [])
        ]
        self.report.files[file_name] = FileHistory(
            file_name, added, deleted, summary.strip(), refs, renamed_from or None
        )
        r = self.report
        return (f"Recorded {file_name}. Report has {len(r.files)} file(s), "
                f"+{r.total_additions} −{r.total_deletions}.")

    def render_report(
        self,
        overall_summary: str,
        period: str | None = None,
        scope: str | None = None,
        title: str | None = None,
    ) -> str:
        r = self.report
        r.overall_summary = overall_summary.strip()
        r.period = period or None
        r.scope = scope or None
        r.title = (title or "").strip()
        path = render_report(r, self.out_path)
        for extra in self.extra_out_paths:
            render_report(r, extra)
        return f"Report with {len(r.files)} file(s) written to {path}."

    def tool_functions(self) -> dict[str, Callable[..., Any]]:
        """Tool name -> bound method, keyed to match REPORT_TOOL_SPECS."""
        return {
            FILE_HISTORY_SPEC.name: self.file_history,
            RENDER_REPORT_SPEC.name: self.render_report,
        }


# --- example ------------------------------------------------------------------

def _example_report(builder: ReportBuilder) -> None:
    """Fill `builder` with sample data, as an agent would for
    "what changed in agentkit/ over the last month?"."""
    c1 = {"sha": "0d15523aa", "subject": "Split shared framework into agentkit",
          "date": "2026-11-14T13:42:00", "author": "dev"}
    c2 = {"sha": "8816e43bb", "subject": "Add Ollama model with tool support",
          "date": "2026-11-20T10:09:00", "author": "dev"}
    c3 = {"sha": "d4f6f05cc", "subject": "Add Claude model integration",
          "date": "2026-12-08T15:15:00", "author": "dev"}
    c4 = {"sha": "3d6cb5ddd", "subject": "Report tool failures to the model as errors",
          "date": "2026-12-10T15:34:00", "author": "dev"}
    sample = [
        ("agentkit/models/claude_model.py", 273, 2, [c3, c4],
         "New Claude backend: maps Messages and ToolSpecs to the Anthropic API and "
         "marks failed tool results as errors.", None),
        ("agentkit/models/ollama_model.py", 185, 1, [c2],
         "First model backend, for local Ollama models with native tool calls.", None),
        ("agentkit/tools/git.py", 159, 8, [c1, c4],
         "Read-only git tool: subcommand allowlist, blocked write flags, output cap. "
         "Failures now raise GitToolError instead of returning text.", "tools/git.py"),
        ("agentkit/core/loop.py", 145, 1, [c1, c4],
         "Agent loop implemented: call the model, run requested tools, stop when the "
         "model replies without tool calls.", None),
        ("agentkit/README.md", 120, 9, [c1, c3], "Documents the loop, models and git tool.", None),
        ("agentkit/core/types.py", 83, 0, [c1], "Shared dataclasses for messages, tools and runs.", None),
        ("agentkit/config.py", 30, 0, [c2], "Reads OLLAMA_HOST from the environment or .env.", None),
    ]
    for name, added, deleted, commits, summary, renamed in sample:
        builder.file_history(name, added, deleted, summary, commits, renamed)


def main(argv: list[str] | None = None) -> None:
    """Render an example report from sample data, through the same methods the agent calls.

        python -m agents.summarizer.tools.visualize                 # HTML in the temp dir
        python -m agents.summarizer.tools.visualize --open          # ...and open it
        python -m agents.summarizer.tools.visualize --out r.md      # Markdown
        python -m agents.summarizer.tools.visualize --empty         # a report with no changes
        python -m agents.summarizer.tools.visualize --specs         # print the tool specs
    """
    import argparse
    import json
    import tempfile
    import webbrowser

    parser = argparse.ArgumentParser(
        prog="python -m agents.summarizer.tools.visualize",
        description="Render an example change report from sample data.",
    )
    parser.add_argument(
        "--out",
        default=str(Path(tempfile.gettempdir()) / "swarm_change_report.html"),
        help="report path; .md writes Markdown (default: a temp .html file)",
    )
    parser.add_argument("--open", action="store_true", help="open the report in a browser")
    parser.add_argument("--empty", action="store_true", help="render with no files recorded")
    parser.add_argument("--specs", action="store_true", help="print the tool specs as JSON and exit")
    args = parser.parse_args(argv)

    if args.specs:
        print(json.dumps([vars(s) for s in REPORT_TOOL_SPECS], indent=2))
        return

    builder = ReportBuilder(args.out)
    if not args.empty:
        _example_report(builder)
    print(builder.render_report(
        "[example data] agentkit gained its model layer (Ollama, then Claude) and a "
        "read-only git tool; the agent loop now reports tool failures to the model as errors.",
        period="Nov 10 – Dec 10, 2026",
        scope="agentkit",
    ))
    if args.open:
        webbrowser.open(Path(args.out).resolve().as_uri())


if __name__ == "__main__":
    main()
