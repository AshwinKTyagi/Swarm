"""Tests for GitTool.

Run from the repo root with:
    python3 -m pytest tests/test_git.py
"""
import subprocess
from pathlib import Path

import pytest

from agentkit.tools import git as git_tool
from agentkit.tools.git import (
    ALLOWED_SUBCOMMANDS,
    MAX_OUTPUT_CHARS,
    TIMEOUT,
    GitTool,
    GitToolError,
)


def _git(repo: Path, *args: str) -> str:
    """Run git in a test repo with a fixed identity (independent of the user's config)."""
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A small git repo with two commits, including a file whose name has a space."""
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "hello.txt").write_text("hello\n")
    _git(tmp_path, "add", "hello.txt")
    _git(tmp_path, "commit", "-q", "-m", "first commit")

    (tmp_path / "hello.txt").write_text("hello\nworld\n")
    (tmp_path / "a file.txt").write_text("spaced\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "second commit")
    return tmp_path


@pytest.fixture
def tool(repo: Path) -> GitTool:
    return GitTool(str(repo))


# --- construction -----------------------------------------------------------

class TestInit:
    def test_accepts_git_repo(self, repo: Path):
        assert GitTool(str(repo)).repo == repo.resolve()

    def test_rejects_non_repo(self, tmp_path: Path):
        with pytest.raises(ValueError, match="Not a git repository"):
            GitTool(str(tmp_path))

    def test_rejects_subdirectory_of_repo(self, repo: Path):
        sub = repo / "sub"
        sub.mkdir()
        with pytest.raises(ValueError):
            GitTool(str(sub))

    def test_resolves_relative_path(self, repo: Path, monkeypatch):
        monkeypatch.chdir(repo)
        assert GitTool(".").repo == repo.resolve()


# --- validation (no subprocess needed) --------------------------------------

class TestValidate:
    def test_empty_command(self, tool: GitTool):
        assert tool._validate([]) == "Empty command"

    @pytest.mark.parametrize("sub", sorted(ALLOWED_SUBCOMMANDS))
    def test_allowed_subcommands_pass(self, tool: GitTool, sub: str):
        assert tool._validate([sub]) is None

    @pytest.mark.parametrize("sub", [
        "push", "commit", "reset", "checkout", "clean", "rm", "config",
        "fetch", "pull", "merge", "rebase", "branch", "tag", "stash",
        "gc", "remote", "submodule", "clone", "init", "apply", "am",
    ])
    def test_disallowed_subcommands_rejected(self, tool: GitTool, sub: str):
        err = tool._validate([sub])
        assert err is not None
        assert f"'{sub}' is not allowed" in err

    def test_subcommand_must_be_first_token(self, tool: GitTool):
        # a global option before the subcommand is not accepted
        assert tool._validate(["-c", "core.pager=sh", "log"]) is not None

    @pytest.mark.parametrize("flag", [
        "--output=/tmp/x",
        "--output",
        "-O",
        "-Ofoo",
        "--open-files-in-pager=vim",
        "--ext-diff",
        "--textconv",
    ])
    def test_blocked_flags_rejected(self, tool: GitTool, flag: str):
        err = tool._validate(["diff", flag, "HEAD"])
        assert err is not None
        assert flag in err

    def test_blocked_flag_after_double_dash_is_a_path(self, tool: GitTool):
        assert tool._validate(["log", "--", "--output"]) is None

    def test_harmless_flags_pass(self, tool: GitTool):
        assert tool._validate(["log", "--oneline", "-n", "5", "--stat"]) is None


# --- run: rejection paths ---------------------------------------------------

class TestRunRejects:
    def test_disallowed_subcommand(self, tool: GitTool):
        with pytest.raises(GitToolError, match="'push' is not allowed"):
            tool.run("push origin main")

    def test_blocked_flag(self, tool: GitTool):
        with pytest.raises(GitToolError, match="--output=/tmp/x"):
            tool.run("diff --output=/tmp/x HEAD")

    def test_blocked_flag_does_not_write_file(self, tool: GitTool, tmp_path: Path):
        target = tmp_path / "written.txt"
        with pytest.raises(GitToolError):
            tool.run(f"diff --output={target} HEAD~1")
        assert not target.exists()

    def test_empty_string(self, tool: GitTool):
        with pytest.raises(GitToolError, match="^Empty command$"):
            tool.run("")

    def test_bare_git(self, tool: GitTool):
        with pytest.raises(GitToolError, match="^Empty command$"):
            tool.run("git")

    def test_unparseable_quotes(self, tool: GitTool):
        with pytest.raises(GitToolError, match="^Couldn't parse arguments"):
            tool.run("log 'unterminated")

    def test_shell_metacharacters_are_not_interpreted(self, tool: GitTool, tmp_path: Path):
        marker = tmp_path / "pwned"
        with pytest.raises(GitToolError):
            tool.run(f"log -n 1; touch {marker}")
        assert not marker.exists()

    def test_does_not_call_subprocess_when_rejected(self, tool: GitTool, monkeypatch):
        def boom(*a, **k):
            raise AssertionError("subprocess.run should not be called")
        monkeypatch.setattr(git_tool.subprocess, "run", boom)
        with pytest.raises(GitToolError):
            tool.run("push")
        with pytest.raises(GitToolError):
            tool.run("diff --ext-diff")


# --- run: real git execution ------------------------------------------------

class TestRunExecutes:
    def test_log_oneline(self, tool: GitTool):
        out = tool.run("log --oneline")
        assert "first commit" in out
        assert "second commit" in out

    def test_leading_git_is_stripped(self, tool: GitTool):
        assert tool.run("git log --oneline") == tool.run("log --oneline")

    def test_show_stat(self, tool: GitTool):
        out = tool.run("show HEAD --stat")
        assert "second commit" in out
        assert "hello.txt" in out

    def test_diff_between_commits(self, tool: GitTool):
        out = tool.run("diff HEAD~1 HEAD -- hello.txt")
        assert "+world" in out

    def test_quoted_path_with_space(self, tool: GitTool):
        out = tool.run("log --oneline -- 'a file.txt'")
        assert "second commit" in out
        assert "first commit" not in out

    def test_runs_against_repo_not_cwd(self, tool: GitTool, tmp_path_factory, monkeypatch):
        monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
        assert "first commit" in tool.run("log --oneline")

    def test_no_output(self, tool: GitTool):
        assert tool.run("diff HEAD HEAD") == "(no output)"

    def test_git_error_is_reported(self, tool: GitTool):
        with pytest.raises(GitToolError, match="^git exited with code ") as exc:
            tool.run("show does-not-exist")
        assert "does-not-exist" in str(exc.value)

    def test_bad_flag_is_reported(self, tool: GitTool):
        with pytest.raises(GitToolError, match="^git exited with code "):
            tool.run("log --bad-flag")

    def test_output_is_truncated(self, repo: Path, tool: GitTool):
        (repo / "big.txt").write_text("line\n" * (MAX_OUTPUT_CHARS // 2))
        _git(repo, "add", "big.txt")
        _git(repo, "commit", "-q", "-m", "big file")

        out = tool.run("show HEAD")
        assert "[truncated" in out
        assert "narrow the query" in out
        assert out.index("\n...[truncated") == MAX_OUTPUT_CHARS

    def test_output_under_limit_not_truncated(self, tool: GitTool):
        assert "[truncated" not in tool.run("log")


# --- run: subprocess failure modes (mocked) ---------------------------------

class TestRunSubprocessFailures:
    def test_timeout(self, tool: GitTool, monkeypatch):
        def raise_timeout(*a, **k):
            raise subprocess.TimeoutExpired(cmd=a[0], timeout=TIMEOUT)
        monkeypatch.setattr(git_tool.subprocess, "run", raise_timeout)
        with pytest.raises(GitToolError, match=f"^timed out after {TIMEOUT}s"):
            tool.run("log")

    def test_git_not_installed(self, tool: GitTool, monkeypatch):
        def raise_fnf(*a, **k):
            raise FileNotFoundError("git")
        monkeypatch.setattr(git_tool.subprocess, "run", raise_fnf)
        with pytest.raises(GitToolError, match="^git is not installed$"):
            tool.run("log")

    def test_command_is_hardened(self, tool: GitTool, monkeypatch):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

        monkeypatch.setattr(git_tool.subprocess, "run", fake_run)
        assert tool.run("log -n 1") == "ok\n"

        cmd = captured["cmd"]
        assert cmd[:2] == ["git", "--no-pager"]
        assert "core.fsmonitor=false" in cmd
        assert "core.pager=cat" in cmd
        assert cmd[cmd.index("-C") + 1] == str(tool.repo)
        assert cmd[-3:] == ["log", "-n", "1"]

        kwargs = captured["kwargs"]
        assert kwargs["timeout"] == TIMEOUT
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"

    def test_stderr_falls_back_to_stdout(self, tool: GitTool, monkeypatch):
        monkeypatch.setattr(
            git_tool.subprocess, "run",
            lambda cmd, **k: subprocess.CompletedProcess(cmd, 2, stdout="from stdout\n", stderr=""),
        )
        with pytest.raises(GitToolError, match="^git exited with code 2: from stdout$"):
            tool.run("log")
