# 05: Live lines on a terminal

Status: resolved

Blocked by: 01, 03

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 12 to 17, 23, 24 and 50 to 52.

**What to build:** On a terminal, each running entry of a parallel batch owns one line that is redrawn in place and turns into its result line, in the look approved in ticket 02.

- [x] A running entry's line shows a spinner, its bold name, the dimmed last line of its output (its command until it writes any) and its elapsed time
- [x] When the entry ends, the line becomes its result line; a failure block is printed above the live lines
- [x] A line wider than the terminal is cut with `…` and never wraps
- [x] With more entries than terminal rows, only running entries are redrawn and finished lines scroll away above
- [x] Without a terminal nothing is redrawn: the output is exactly that of ticket 03
- [x] Ctrl-C during a batch leaves the terminal clean: cursor back, no half-drawn line
- [x] Frame tests at the new display seam: the display is fed events and asked for one frame as text at a fixed width and height, with elapsed time passed in. They cover the running line, the last output line, the command before any output, the cut, and more entries than rows. No threads, no clock, no ANSI codes in the assertions
- [x] The `MetaBakebook` integration fixture test gains one check: the piped output of a parallel batch with a failing SubBakebook has no redraw codes and shows that SubBakebook's stdout and stderr merged in written order
- [x] `bake foreach` over this repo's examples run for real: in parallel on a terminal, with a failing entry, with `--keep-going`, and piped to a file. Results under Comments
- [x] The console output guide and the `MetaBakebook` page of the docs site show the new output
- [x] A `batch-many` scene added to the `console-demo` group: more entries than a typical terminal has rows, some slow, run for real on a terminal
- [x] The prototype script of ticket 02 is deleted

## Comments

2026-11-30: Built.

- `BatchDisplay.frame(width, height, now)` in `src/bake/ui/run/display.py`, ported from the prototype: spinner from `now` (10 fps), bold name padded to the longest, dimmed last visible output line (`\r` progress shows its last state, ANSI stripped, blank lines skipped) or `$ command`, elapsed time right-aligned in a 6-column field. Capped at 100 columns, cut with `…`. With more running entries than `height - 1`, the frame ends in `… N more running`. Frame tests: `tests/unit/bake/ui/run/test_display.py`.
- `ParallelCliTaskRunner` draws the frame with Rich `Live` (transient) only when `console.err.is_interactive`; otherwise nothing changes from ticket 03. Printing goes through a print lock so a result line and its failure block are never split by another entry's line.
- `console.out`/`console.err` now pass `force_interactive=False` in GitHub Actions: Rich treated the forced terminal as interactive, so CI would have been redrawn.
- Ctrl-C (story 50): `run_lines` takes `on_start(proc)`; the runner keeps the running processes and on `KeyboardInterrupt` stops printing, kills every process tree in parallel, drops queued entries and re-raises without waiting (exit 130). Unit test `TestParallelCtrlC` (SIGINT to self, POSIX only).
- Fixed a ticket 03 bug found by the real runs: `console.print` merges `Text` objects, so `GutterLine` never wrapped under its gutter (the terminal wrapped it, gutter lost) and was cut by the console width when piped. `GutterLine.__rich__` now keeps it apart and `print_lines` prints with `crop=False`. Tests: `tests/unit/bake/ui/test_look.py`.
- `bake console-demo batch-many`: 40 entries, 12 at a time, one 4-second entry.
- Docs: `src/bake/ui/README.md` (Batch display) and `docs/site/bakelib/meta-bakebook.mdx`.
- The prototype `.scratch/batch_display_prototype.py` (main checkout) is deleted.

Real runs on a pseudo-terminal (a pty with a fixed size, the screen replayed with `pyte` and dumped at given times; frames trimmed, blank lines dropped by the dump):

```
$ bake foreach lint                       # 80x30, exit 1 (examples/simple has no lint)
----- frame (t=7.5s) -----
⠧ examples/python-package  $ bake -C examples/python-package lint           4.7s
⠧ examples/simple          $ bake -C examples/simple lint                   4.7s
----- end -----
✗ examples/simple          exit 2  7.4s
  │ Usage: bake [OPTIONS] COMMAND [ARGS]...
  │ Try 'bake --help' for help.
  │ ╭─ Error
  │ ──────────────────────────────────────────────────────────────────────╮
  │ │ No such command 'lint'.
  │ │
  │ ╰───────────────────────────────────────────────────────────────────────────
  │ ───╯
✓ examples/python-package  9.3s
1 passed, 1 failed in 9.3s
  ✗ examples/simple (exit 2)

$ bake foreach --keep-going lint          # 80x30, exit 1
----- frame (t=9.0s) -----
⠙ examples/python-package  ❯ uv run deptry .                                6.1s
⠙ examples/simple          ╰────────────────────────────────────────────…   6.1s
----- end -----
✓ examples/python-package  7.9s
✗ examples/simple          exit 2  9.8s
  │ Usage: bake [OPTIONS] COMMAND [ARGS]...
  ...
1 passed, 1 failed in 9.8s
  ✗ examples/simple (exit 2)

$ bake foreach lint > out.txt 2>&1        # exit 1; no ESC and no \r in the file
✗ examples/simple          exit 2  7.8s
  │ Usage: bake [OPTIONS] COMMAND [ARGS]...
  │ Try 'bake --help' for help.
  │ ╭─ Error ─────────────────────────────────...──╮
  │ │ No such command 'lint'.                      │
  │ ╰─────────────────────────────────────────...──╯
✓ examples/python-package  11.5s

1 passed, 1 failed in 11.5s
  ✗ examples/simple (exit 2)

$ bake console-demo batch-fail            # 100x24, failure block printed above the live line
----- frame (t=5.1s) -----
⠋ examples/simple          $ sleep 0.4                                                          0.1s
⠋ examples/python-package  out                                                                  0.1s
⠋ examples/docs            $ sleep 1.5                                                          0.1s
----- frame (t=5.6s) -----
✓ examples/simple          0.4s
✗ examples/python-package  exit 3  0.6s
  │ out
  │ warning: lockfile is stale
  │ out again
  │ error: boom (from stderr)
⠴ examples/docs            $ sleep 1.5                                                          0.6s
----- end, exit 1 -----
  ... same lines, ✓ examples/docs 1.5s, then 2 passed, 1 failed in 1.5s

$ bake console-demo batch-many            # 60x12: more running entries than rows
----- frame (t=6.0s) -----
✓ examples/ex-09  2.2s
⠸ examples/ex-02  progress 70%                          2.3s
⠸ examples/ex-03  progress 70%                          2.3s
  ... 8 more live lines
⠸ examples/ex-16  progress 10%                          0.1s
  … 2 more running
----- end, exit 0 -----
  ... finished lines scrolled away above
✓ examples/ex-39  4.5s
40 passed in 11.9s

$ bake console-demo batch-many            # 60x30, Ctrl-C at 6.5s
----- frame (t=6.4s) -----
✓ examples/ex-00  0.9s
  ... 11 more result lines
⠧ examples/ex-03  progress 100%                         3.7s
⠧ examples/ex-07  resolving                             3.7s
  ... 10 more live lines
----- Ctrl-C sent (t=6.5s) -----
----- end, exit 130 (t=7.7s) -----
✓ examples/ex-00  0.9s
  ... result lines only, no live line left
cursor hidden: False | cursor col: 0
```

After Ctrl-C the cursor is shown (`ESC[?25h`), the live lines are erased and no `echo progress` child is left (`pgrep`). Caveat seen in that run: the tty driver discards output still queued when it handles `^C` (POSIX `NOFLSH` off), so a frame half written at that instant is lost and the erase that follows takes a few result lines above with it. The harness drains the pty slowly, which makes the queue large; a terminal emulator drains it at once. Not fixable from bake.

`NO_COLOR=1 bake console-demo batch` on a pty: the only escape codes are cursor moves and line erases (`ESC[1A`, `ESC[2K`, `ESC[?25l`, `ESC[?25h`), no colour.

Integration check added to `tests/integration/fixtures/bakelib/test_meta_bakebook.py`: piped `bake foreach boom` with SubBakebook `a` failing shows `│ first out`, `│ then err`, `│ last out` in that order and no ESC or `\r`.
