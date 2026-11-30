# 03: Plain display for a parallel batch

Status: ready-for-agent

Blocked by: 02

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 18 to 22, 25 to 31, 36 to 49 and 71 to 74.

**What to build:** A parallel batch prints the new look as plain appended lines, on a terminal and off it: one result line per entry with its time, a failed entry's output at once, and a one-line summary. This is the tracer bullet for the display: the live lines of ticket 05 are added on top of it.

- [ ] The shared pieces live in the UI layer, not inside the batch display: the marks with their ASCII fallbacks (the table in the spec's Solution), the duration format, the `│` gutter block and the `✓ name  time` / `✗ name  exit N  time` result line. Tickets 04, 06 and 07 reuse them
- [ ] The display is its own module: the runners send it events (an entry started, an entry wrote a line, an entry ended with an exit code) and it decides what is printed. The runners keep processes, threads, fail-fast and the exit code
- [ ] A parallel entry's output is read line by line while the command runs, stderr merged into stdout, and kept for the failure block
- [ ] A finished entry prints `✓ name  time`; a failed one prints `✗ name  exit N  time`, followed at once by its full output under a `│` gutter, in written order, with no rules and no stdout or stderr dividers
- [ ] `show_success_output` prints a passing entry's output the same way; `show_fail_output=False` keeps a failure to its one line
- [ ] No start lines are printed for a parallel batch
- [ ] The summary is one line (`3 passed, 1 failed, 2 skipped in 4.2s`) followed by the failed names only, each with its exit code. Entries never started after a fail-fast stop count as skipped. `show_summary=False` drops it and the batch still exits 1 on a failure
- [ ] `--dry-run` prints one `● name  $ command` line per entry and no summary
- [ ] Names are bold; commands, times and counts are dimmed; the marks fall back to plain text where the console has no Unicode or colour, by the rule the console helpers already use
- [ ] `show_count` is removed from the runners and from every caller, `MetaBakebook` and bakefile's own Bakebook included
- [ ] A sequential batch keeps working; it takes the new summary and may keep its old start and status lines until ticket 04
- [ ] The runner unit tests are rewritten at the existing seam (the command run faked, output captured as text with no terminal). The fake hands the runner output lines while the command runs. Fail-fast, keep-going and exit code tests keep their meaning
- [ ] The console output guide beside the UI code describes the batch display and the runner options
- [ ] A `console-demo` command group in this repo's own `bakefile.py` (not in `examples/`), kept after the spec lands, with the scenes `batch` (all pass), `batch-fail` (one entry fails, its stdout and stderr interleaved) and `dry-run`. Each scene's code is short and readable. The scenes run for real, on a terminal and piped, with the output under Comments

## Comments
