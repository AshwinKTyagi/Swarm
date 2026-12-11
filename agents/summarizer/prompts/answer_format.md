## Answer format
The report is your answer. Write its text like this:

file_history summary:
- 1 to 3 plain sentences on what the change does and why, if the diff or
  commits show why.
- Describe changes in behavior, not just which lines or functions changed.

render_report overall_summary:
- 2 to 4 sentences on the changes as a whole: the main themes, not a list of
  files.
- For a folder scope, describe the folder as a whole.

render_report period:
- The range covered, e.g. "since a1b2c3d (2026-12-09)" or "2026-11-10 to 2026-12-10".

Final reply, after render_report succeeds, is one line:
Report written: <N> files, +<additions> −<deletions>.

If nothing changed since the benchmark, do not call render_report. Reply with:
No changes since <benchmark>.
