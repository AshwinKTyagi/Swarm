
import shlex
import subprocess
from pathlib import Path

# read only git subcommands
ALLOWED_SUBCOMMANDS = {
    'log', 'show', 'diff', 'blame', 'shortlog', 'rev-list', 'rev-parse',
    'ls-files', 'ls-tree', 'cat-file', 'for-each-ref', 'describe', 'grep',
    'merge-base', 'name-rev'
}

# dangerous flags that can write/exec on read-only commands
BLOCKED_FLAG_PREFIXES = (
    '--output',
    '-O', '--open-files-in-pager',
    '--ext-diff', 
    '--textconv'
)

# constants
MAX_OUTPUT_CHARS = 8000
TIMEOUT = 20

GIT_TOOL_SPEC = {
    "name": "git",
    "description": (
        "Runs a read-only git command in the repository and return its output. "
        "Pass the arguments after 'git', e.g. 'log -- oneline -n 20 or "
        "'show HEAD~3 --stat' or 'blame -L 10,30 src/app.py'."
        f"Allowed subcommands: {', '.join(sorted(ALLOWED_SUBCOMMANDS))}."
        f"Output is truncated to {MAX_OUTPUT_CHARS} characters, so prefer "
        "narrow queries (-n, -- since, --stat, a path filter)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "args": {
                "type": "string",
                "description": "Arguments after 'git', e.g. 'log' --oneline -n 20"
            }
        },
        "required": ["args"],
    },
}


class GitTool:
    """Parses and runs allowlisted, read-only git commands for any agent - guards against unsafe git commands"""
    def __init__(self, repoPath: str) -> None:
        self.repo = Path(repoPath).resolve()
        if not(self.repo / ".git").exists():
            raise ValueError(f"Not a git repository: {self.repo}")
        
    
    def _validate(self, tokens: list[str]) -> str | None:
        """Return error message or None if command is allowed"""
        if not tokens:
            return "Empty command"
        
        sub = tokens[0]
        if sub not in ALLOWED_SUBCOMMANDS:
            return (f"Subcommand '{sub}' is not allowed. "
                    f"Allowed: {', '.join(sorted(ALLOWED_SUBCOMMANDS))}")
            
        for t in tokens:
            if t == '--': # not a flag
                break
            if any(t.startswith(p) for p in BLOCKED_FLAG_PREFIXES):
                return f"Flag '{t}' not allowed because it can write or run programs."
            
    def run(self, args: str) -> str:
        try:
            tokens = shlex.split(args)
        except ValueError as e:
            return f"Couldn't parse arguments: {e}"
        
        if tokens and tokens[0] == 'git':
            tokens = tokens[1:]
            
        if (err := self._validate(tokens)):
            return f"ERROR: {err}"
        
        cmd = [
            "git", "--no-pager",
            "-c", "core.fsmonitor=false",   # repo config can't trigger a hook program
            "-c", "core.pager=cat",
            "-C", str(self.repo),
            *tokens,
        ]
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors='replace',
                timeout=TIMEOUT,
                stdin=subprocess.DEVNULL,
                env={"GIT_TERMINAL_PROMPT": "0", "PATH": "/usr/bin:/bin:/usr/local/bin"},
            )
            
        except subprocess.TimeoutExpired:
            return f"ERROR: timed out after {TIMEOUT}s. Narrow the query (-n, --since, a path)"
        except FileNotFoundError:
            return f"ERROR: git is not installed"
        
        # model gets real error so it can try to fix it
        out = result.stdout
        if result.returncode != 0:
            return f"ERROR (exit {result.returncode}): {result.stderr.strip() or out.strip()}"
        
        if not out.strip():
            return "(no output)"
        
        if len(out) > MAX_OUTPUT_CHARS:
            out = (out[:MAX_OUTPUT_CHARS] 
                   + f"\n...[truncated {len(out) - MAX_OUTPUT_CHARS} chars; narrow the query]")
            
        return out        
    
if __name__ == '__main__':
    import sys
    
    tool = GitTool(sys.argv[1] if len(sys.argv) > 1 else ".")
    
    for a in ["log --oneline -n 5", "git show HEAD --stat", "push origin main",
              "diff --output=/tmp/x HEAD", "log --bad-flag", "log -n 3 -- 'a file.txt'"]:
        print(f"$ git {a}\n{tool.run(a)}\n")