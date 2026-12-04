# 03: Plain display for a parallel batch

Status: resolved

Blocked by: 02

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 18 to 22, 25 to 31, 36 to 49 and 71 to 74.

**What to build:** A parallel batch prints the new look as plain appended lines, on a terminal and off it: one result line per entry with its time, a failed entry's output at once, and a one-line summary. This is the tracer bullet for the display: the live lines of ticket 05 are added on top of it.

- [x] The shared pieces live in the UI layer, not inside the batch display: the marks with their ASCII fallbacks (the table in the spec's Solution), the duration format, the `│` gutter block and the `✓ name  time` / `✗ name  exit N  time` result line. Tickets 04, 06 and 07 reuse them
- [x] The display is its own module: the runners send it events (an entry started, an entry wrote a line, an entry ended with an exit code) and it decides what is printed. The runners keep processes, threads, fail-fast and the exit code
- [x] A parallel entry's output is read line by line while the command runs, stderr merged into stdout, and kept for the failure block
- [x] A finished entry prints `✓ name  time`; a failed one prints `✗ name  exit N  time`, followed at once by its full output under a `│` gutter, in written order, with no rules and no stdout or stderr dividers
- [x] `show_success_output` prints a passing entry's output the same way; `show_fail_output=False` keeps a failure to its one line
- [x] No start lines are printed for a parallel batch
- [x] The summary is one line (`3 passed, 1 failed, 2 skipped in 4.2s`) followed by the failed names only, each with its exit code. Entries never started after a fail-fast stop count as skipped. `show_summary=False` drops it and the batch still exits 1 on a failure
- [x] `--dry-run` prints one `● name  $ command` line per entry and no summary
- [x] Names are bold; commands, times and counts are dimmed; the marks fall back to plain text where the console has no Unicode or colour, by the rule the console helpers already use
- [x] `show_count` is removed from the runners and from every caller, `MetaBakebook` and bakefile's own Bakebook included
- [x] A sequential batch keeps working; it takes the new summary and may keep its old start and status lines until ticket 04
- [x] The runner unit tests are rewritten at the existing seam (the command run faked, output captured as text with no terminal). The fake hands the runner output lines while the command runs. Fail-fast, keep-going and exit code tests keep their meaning
- [x] The console output guide beside the UI code describes the batch display and the runner options
- [x] A `console-demo` command group in this repo's own `bakefile.py` (not in `examples/`), kept after the spec lands, with the scenes `batch` (all pass), `batch-fail` (one entry fails, its stdout and stderr interleaved) and `dry-run`. Each scene's code is short and readable. The scenes run for real, on a terminal and piped, with the output under Comments

## Comments

2026-11-30: Built. Where things live, for tickets 04 to 07:

- Shared pieces: `src/bake/ui/look.py`: `Marks`, `MARKS` (chosen once by `supports_unicode()`, the rule `console.ARROW` now takes from it), `UNICODE_MARKS`, `ASCII_MARKS`, `format_duration`, `result_line`, `start_line`, `gutter_block` / `GutterLine` (wraps under a repeated gutter on a terminal, whole when piped), `print_lines(console, lines)` (drops every style on a no-colour console), `to_plain`.
- Display: `src/bake/ui/run/display.py`: `Entry`, `EntryStarted`, `EntryWrote`, `EntryEnded`, `Event`, `BatchDisplay` with `apply`, `summary`, `dry_run`. `frame()` is left to ticket 05.
- Reading lines: `run_lines(cmd, *, on_line, cwd, env) -> int` in `src/bake/ui/run/main.py` (stderr merged into stdout, child killed on an exception). The runner tests fake it.
- The sequential runner keeps `START Running ...` and `SUCCESS`/`ERROR` lines and only feeds the display for the summary; dry run is the new `●` lines for both runners. `CompletedCliTask` and `runner.completed` stay (a parallel result carries the merged output as `stdout`).
- Not done here: Ctrl-C during a parallel batch still waits for running children (story 50, ticket 05).

Real runs (`script -q /dev/null` for the terminal; the terminal output is identical to piped once ANSI codes are stripped, colours: bold names, dim times, red `exit 3`, coloured counts):

```
$ bake console-demo batch | cat
✓ examples/simple          0.5s
✓ examples/docs            0.8s
✓ examples/python-package  1.3s

3 passed in 1.3s

$ bake console-demo batch-fail | cat        # exit 1
✓ examples/simple          0.4s
✗ examples/python-package  exit 3  0.6s
  │ out
  │ warning: lockfile is stale
  │ out again
  │ error: boom (from stderr)
✓ examples/docs            1.5s

2 passed, 1 failed in 1.5s
  ✗ examples/python-package (exit 3)

$ bake console-demo dry-run | cat
● examples/simple          $ bake update -ff
● examples/python-package  $ bake update -ff

$ PYTHONIOENCODING=ascii bake console-demo batch-fail | cat
+ examples/simple          0.4s
x examples/python-package  exit 3  0.6s
  | out
  | warning: lockfile is stale
  ...
  x examples/python-package (exit 3)
```

`NO_COLOR=1` on a terminal: same Unicode marks, no escape codes at all.
