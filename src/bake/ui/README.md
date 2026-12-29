# Console output

Coding rules live in `CODING_STANDARDS.md`. Read `docs/site/usage/output-style.mdx` before choosing a colour, a weight, a mark or a spinner for new output.

## Color Output

### Console Output Pattern

**Use the `console` module from `bake.ui` for all user-facing output:**

```python
from bake.ui import console

console.success("Lint passed")  # ✓ Lint passed (green mark)
console.info("Using Python 3.15")  # ● Using Python 3.15 (blue mark)
console.skip("Nothing to run")  # - Nothing to run (dim mark)
console.info("Using Python 3.15", label="NOTE")  # NOTE Using Python 3.15
console.warning("lockfile is stale")  # ! lockfile is stale (yellow)
console.error("Command failed")  # ✗ Command failed (red mark)

# Your own label, label style and emoji
console.prefix("Deployed v1.2", label="DEPLOY", label_style="bold magenta")

# Command echo (arrow is chrome, command text always plain)
console.cmd("bake build")  # ❯ bake build
console.cmd(cmd_str, arrow_style="bold red")  # e.g. echo a failed command

# Echo messages (plain, stdout, accepts any type)
console.echo("Processing data")
console.echo({"key": "value"})  # prints dict
```

The marks come from `MARKS` in `bake/ui/look.py` (see Shared look below), so a helper and a batch result look the same. No emoji and no built-in words (`SUCCESS`, `INFO`, ...). In GitHub Actions, `warning` and `error` print the `::warning::` / `::error::` annotations instead, without colour or style, since GitHub shows an ANSI code in an annotation as text. They escape `%`, `\r` and `\n` in the message, so pass it unescaped: the annotation then holds every line of it.

**Rich Markup in Messages:**

You can use Rich's `[tag]text[/tag]` markup syntax for emphasis:

```python
# Highlight paths or commands
console.error(f"File {path} already exists")
console.info(f"Run [code]bakefile init --inline[/code] to create one")

# Common markup tags
# [bold], [italic], [underline]
# [red], [green], [yellow], [blue]: a word that needs the reader, never a whole sentence
# [code] or backticks for monospace
```

**Markup kwarg scope (labeled helpers):**

- Rich print kwargs (`style`, `emoji`, `markup`, `highlight`, ...) apply to the **message only**: the mark or label is a `Text` object and never affected. Chrome styling uses its own params (`label_style` on `prefix`, `arrow_style` on `cmd`) so rich kwargs are never shadowed
- `console.success("tests[unit] passed", markup=False)` keeps the green mark, prints message literally
- With markup on (default), rich parses the message: `[unit]`-style tags are consumed, stray `[/tag]` raises `MarkupError`
- For message text that may contain brackets (paths, globs, subprocess output), pass `markup=False`
- A text that already holds ANSI codes is never highlighted, also with `highlight=True`: a style inside a code would break it
- For text that must print exactly as written (no markup, highlighting or emoji shortcodes), spread `**console.VERBATIM`: `console.error(str(exc), **console.VERBATIM)`
- Inside a step shown as one row (a collapsing step's window), a stderr helper's message goes into that window with the step's output, so it is gone when the step passes
- While a live area shows on the terminal, stdout on that terminal is treated like stderr: `echo`, `info`, `skip` and `success` go into the window, and `warning`, `error` and `prefix` print above the live area. A redirected stdout keeps getting every line, so data still reaches a pipe. In GitHub Actions a workflow command that bake prints starts on its own line, also after output that ended without a newline (see `run()` below)

**Stream separation:**

- `echo()` → stdout: machine-readable data (values meant for piping/capture)
- Everything else (`info`, `skip`, `success`, `step`, `warning`, `error`, `cmd`, `block`) → stderr: human progress output

This keeps `bake my-task | grep value` clean: data on stdout, progress noise on stderr.

**Delimiting output sections:**

- A block of work that runs commands is a `step` (see Steps below): it always ends with a pass or fail result line
- `block()` frames output that is not a step, and prints its closing line in `finally`
- A heading over a list of lines is `info()`
- Rules only in the frame helpers: `block()` frames its body in `=====` / `-----` rules with an `END title` closer, and its frame options (`line_style`, `title_mode`, `start_label`, `end_label`, `end_title`, `outer_line_char`, `inner_line_char`) apply. `line()` draws a bold `=` rule and `thin_line()` a dim `-` rule; their title may be a styled `Text`, printed plain without colour. No other helper prints a rule

```python
with console.block("Running tests"):
    bakebook.ctx.run("pytest")
```

```
======================================================================
Running tests
----------------------------------------------------------------------
...
========================= END Running tests ==========================
```

`script_block(title, script)` prints the script raw (no gutter, indent, markup or wrapping) inside a `block` frame, so it copies cleanly from its first line to its last. In GitHub Actions it prints `::group::title`, the script and `::endgroup::` instead, which the log viewer folds into one row, and a script line that reads as a workflow command gets a `│`.

**Plain (no-color) output:**

- Any console function accepts `no_color=True` to emit zero ANSI codes, on stdout and stderr: the codes inside the given text go too
- `NO_COLOR` drops only the styles that bake and rich add on the default consoles
- On a stderr without colour (a pipe, `NO_COLOR`), every helper but `echo` also drops the ANSI codes inside its text. Without `no_color=True`, `echo` and anything on stdout keep the codes of their text, except inside a collapsed step, where `NO_COLOR` drops them
- The marks stay; only the ANSI codes go. A caller's own label gets brackets (`[DEPLOY] msg`)
- Use for machine-parseable output: `console.echo(value, no_color=True)`
- Without Unicode (the console's encoding, `supports_unicode()`), the marks fall back to `ASCII_MARKS`

**Type hints:**

- `success(message: str)`, `warning(message: str)`, `error(message: str)` - strings only
- `info(message: Any)` - accepts any object type

## Steps

`with console.step(name):` (also `ctx.step`) opens a named, timed block of work like a sequential batch entry: `● name` on entry, then `✓ name  time` or `✗ name  exit N  time` when the block ends. An exception re-raises after the `✗` line, its exit code taken from `typer.Exit`, `CalledProcessError`, or 1. Inside a step, a `ctx.run` result line dims its command name so the step's own bold result line stands out. A step opened inside another, and the rows of a batch run inside one, are indented two spaces for each step around them; a batch inside a step pads its names to that step's width less the indent. A batch name longer than that widens the step's row (`widen_step`), so the step's time and the rows printed after it line up with the batch; rows already printed stay where they are.

```
● Setting up tools
❯ mise install
mise all tools are installed
✓ mise install  0.5s                       ← dimmed name; ctx.step leaves it out
✓ Setting up tools  1.8s                   ← bold name
```

A step that exits 0 can end two more ways, set with `mark_step(status, note)` from `bake/ui/run/step.py` while it runs: `warned` (`! name  time`, yellow) and `skipped` (`- name  note  time`, dim). A `RunSummary.warning` added inside a step, or a warning `RunSummary.absorb` takes in there, marks it, and every step around it, as warned. A non-zero exit always shows `✗`.

`ctx.step` always passes `quiet_commands`, whatever the log verbosity (`bake -v` sets the log level only, ADR 0014): in a step shown as an open block (not collapsed, not folded into another, not a GitHub Actions group), a command that passes prints no result line, as the step's own line reports it. A failing command keeps its line. A plain command that wants to show every result line declares its own output flag and opens a `console.step(name)` without `quiet_commands`.

The current step lives in a `contextvar` (`bake/ui/run/step.py`), so `run()` sees it without a `ctx`.

- `collapse=True` on an interactive terminal: one spinner line with an 8-line window over every `run()` inside (a `script_block`, batch or other console output still prints above the window), then only the step's result line on a pass. A failure prints the `✗` line and, under the `│` gutter, one result line per finished command and the full output of the failing one. The commands read their output through pipes, not a pty. Without an interactive terminal it prints as `collapse=False`. A step inside a collapsing step folds into its window. A batch run inside it draws its running rows under the step's line instead of in a live display of its own, and keeps its finished rows there; when the step ends its result line prints first and the batch's rows follow, so the step heads its rows. A batch that streams runs captured there, as a collapsed batch.
- GitHub Actions: the outermost step prints `::group::name` instead of its `●` line and its result line after `::endgroup::`, so the result shows while the group is folded.
- A nested bake prints as a local run: no workflow commands (`::group::`, `::error::`, `::warning::`) but `::add-mask::`. A bake is nested when another bake holds its output: run captured (`run_lines`, `capture_output=True`, a collapsed run), inside a step, or by a nested bake. `_prepare_subprocess_env` sets the internal `_BAKE_NESTED` on every command it runs then, since it cannot tell which one is a bake, and `bake_settings.github_actions_workflow_commands()` reads it. Held output runs no workflow command but `::add-mask::`: only a mask leaves the `│` gutter, since without it the secret stands in the log. A tool's `::error::` prints as text. `console.error` and `console.warning` make annotations.
- `dry_run=True` turns collapse off, so each command prints its `❯` line, and a step that passes prints no result line, as nothing ran (a failure still prints `✗`, a `skipped` or `warned` mark still prints its line). `ctx.step` passes `--dry-run` to it, as `ctx.run` does.
- `name_width=N` pads the name in the result line (and the live line) to N columns, so the rows of several steps line up. The stepped commands pass the longest step name of the run, or of a step's `nested_rows` one indent in, widened by any wider nested row as the run goes; `bake update` hands its width to `post-update` in the internal variable `_BAKE_ROW_WIDTH`.
- `console.success`, `console.info` and `console.skip` (to stderr) inside a step that has a window go into it like a command's output: gone on a pass, under the gutter on a failure. `console.warning` and `console.error` print loose, above the window, unless `console.error(..., fold=True)` puts the error in the window, for a step that always fails after it. `console.error` ignores `fold` when it writes GitHub workflow commands (the top-level bake under Actions): the `::error::` annotation prints at once.

`StepBatch(names, collapse=..., name_width=...)` (`bake/ui/run/step_batch.py`) shows steps that run at the same time, since only one live display can exist. `batch.run(jobs, limit)` runs each job on a thread of its own, at most `limit` at once, and each job opens its step with `with batch.step(name):`, which makes the step current in that thread.

- `collapse=True` on an interactive terminal: one live display with a line per running step and up to 3 of its latest output lines under it (`ROW_LINES`), fewer when the running steps would not fit the terminal; a step with no room for any keeps its last line on its own line. A step that ends prints its result line above the display, in finish order, and a failure prints its record under the gutter as a collapsing step does.
- `batch.step(name, fold=False)` keeps that step's output: with `collapse=True` its whole record (every command's lines, untrimmed) follows its result line under the gutter on a pass too, as a failure's does. Elsewhere it changes nothing, since every step prints whole there.
- Elsewhere (a log, GitHub Actions, `collapse=False`, inside another step): each step's output is held and printed whole when it ends, in the order of `names`, in the shape `step()` gives it there (`● name`, the lines, the result line; a `::group::` in GitHub Actions; folded into the outer step's window). A step printed as an open block (not a GitHub Actions group, not folded) runs its commands with `quiet_commands`, as `ctx.step` does, so a passing command prints no result line under either `collapse` setting.
- Every `run()` in a batch step reads its output through pipes into the step's row. `interactive=True` raises, because the terminal is shared. Output printed straight to the console (`console.echo`, `script_block`, a warning) is not held and prints at once.
- Ctrl-C or SIGTERM prints no more rows, starts no more jobs and stops the commands the steps are running. A step stuck in Python code, or in a terminal that takes no output, is left behind after about a second. A step's own exception stops no other step: `batch.run` raises the first one once all have ended.

## A single shell command

`run()` (and `ctx.run`) shows one shell command as a one-entry sequential batch without a summary, keeping `❯` for its start line. The name is the command's first line (redacted with `redact=True`), cut to fit the terminal.

```
❯ echo resolving; sleep 0.3; echo built
resolving
built
✓ echo resolving; sleep 0.3; echo built  0.4s
✓ sleep 0.8  1.0s                                    ← quiet command on a terminal
✗ echo 'resolving deps'; echo 'error: no s…  exit 1  0.9s
  │ resolving deps                                   ← captured failure
  │ error: no solution found
```

- `❯ cmd` comes first, then the command's output, then its result line, the same on a terminal, piped and in CI. A streamed command writes straight to bake's own stdout and stderr: no pty, no relay and no spinner, so a tool sees the real terminal or pipe.
- `capture_output=True` reads the output through plain pipes, never a pty, and prints only the two lines; `stream=True` beside it shows the output live too. The result holds the same exact text either way, with the undecoded output in `stdout_bytes` and `stderr_bytes`.
- Every command ends with `✓ name  time` or `✗ name  exit N  time`, also with `check=False`. A quiet capture that fails with `check=True` follows with the last 50 lines of its output under the `│` gutter (stdout, then stderr), unless `redact=True`; the error holds all of it.
- `stream=False` alone is a quiet command: only the two lines, and the last 50 lines of its output on a failure that raises.
- `redact=True` hides the command and its output everywhere, the errors and the returned result's `repr` included; a failure that raises says so and how to read the output. `echo_cmd` hides the command alone: it stands for it in the lines, the logs and the errors, while `result.args` stays the real command.
- `echo=False` prints nothing but the output, except the result line (and the last lines of a quiet command) of a `check=True` failure.
- A string runs in `/bin/sh`, a list directly; a list is printed quoted, so it can be pasted into a shell. A string that starts with `#!` raises and names `run_script`, which prints its result line under the script's title.
- A shown capture whose output ends without a newline gets one when the command ends, on an interactive terminal and in GitHub Actions, so bake's next line starts at column 0; the captured text never gets it. A streamed command writes to bake's own streams, so bake cannot see where it stopped: in GitHub Actions bake then starts each workflow command it prints on a new line (`bake/ui/open_lines.py`), since a `::error::` glued to a tool's trailing `\x1b[0m` is not an annotation.
- `dry_run=True` prints `❯ cmd` only.

`collapse=True` (not with `stream=False` or `redact=True`, `ValueError` otherwise) shows the latest output instead of streaming it, like `docker build`:

```
⠹ for i in $(seq 1 16); do echo "step $i/16: building module_…              1.4s
  │ step 5/16: building module_5
  │ step 6/16: building module_6
  │ ...                                              ← the last 8 lines
✓ for i in $(seq 1 16); do echo "step $i/16: building module_…  3.0s
```

- Only on an interactive console (`console.err.is_interactive`; no pty needed, so Windows too). Elsewhere it streams as `collapse=False` does.
- stdout and stderr are read on two pipes, line by line, into the display (`BatchDisplay(window=8)`); the window shows their last 8 lines in arrival order, fewer on a short terminal or when several entries run (each running entry keeps its line, and the output lines are shared out), cut with `…`, a `\r` progress line at its last state. `capture_output=True` still returns them apart.
- A pass leaves the result line. A failure leaves the result line and the full output under the `│` gutter, also with `check=False`, since the output was only ever in the window. `echo=False` draws no window: the output is shown live.
- `run_script(collapse=True)` names the window by the script's title.

While the `bake` or `bakefile` CLI runs, SIGTERM raises a `KeyboardInterrupt` subclass on the main thread (`bake/utils/_sigterm.py`), so it stops commands as Ctrl-C does, and the CLI exits 143. Later SIGTERMs are ignored. While a command runs in its own session, only the first Ctrl-C or SIGTERM counts until the command, or every running command of a parallel run, is killed, so a later signal cannot leave a command running. Until then the signal handler only records the signal, since an exception raised at a random point can be dropped by Python or leave a lock held. Every wait checks the record about every 0.1 seconds and raises it. No check runs while the main thread itself writes to a terminal that takes no output, for example a command's last output. After the kill, a second Ctrl-C raises at once again, for example while bake reads the last output. A step that a signal interrupts shows the code bake exits with: 130 for Ctrl-C, 143 for SIGTERM. A SIGTERM or SIGINT that was already ignored (`trap '' TERM`, `nohup`, a script's background job) stays ignored, for bake and for the commands it runs, and a forked child (`multiprocessing`) gets back the handler from before the CLI started. Code that imports bakefile as a library gets no handler, and Windows is unchanged.

`interactive=True` runs the command on bake's own terminal, for commands that prompt through `/dev/tty` (`sudo`, `ssh`, `gpg`, `git` credentials). Every other path starts the command with `start_new_session=True`, so Ctrl-C can kill its whole process tree, which leaves it without a controlling terminal.

- Same session and foreground process group as bake, stdin, stdout and stderr inherited, no pty and no pipes. Windows: a plain inherited `Popen`.
- `❯ cmd` first, then the command's own output, then the result line. No spinner: nothing draws while the command owns the terminal.
- Ctrl-C reaches bake and the command together. bake ignores it while it waits (with a handler, since a child inherits `SIG_IGN`), then raises `KeyboardInterrupt` once the command ends, whatever its exit code. Code 130 without a Ctrl-C is a failure like any other. A timeout kills the command alone, not its process group, which is bake's.
- SIGTERM to bake ends the command alone: SIGTERM first, then SIGKILL if it still runs after 5 seconds.
- `capture_output=True`, `stream`, `collapse=True`, `input` and `redact=True` raise `ValueError`: bake never sees the output.
- Inside a collapsing step the step's window stops before the command and a new one starts after it; the `❯` and result lines print above the window and stay in the step's failure record. Batches do not offer it.

## Batch display

`ParallelCliTaskRunner` and `SequentialCliTaskRunner` (`bake/ui/run/batch.py`) run a list of `CliTask`s; `MetaBakebook.foreach` is built on them. On an interactive console a parallel batch keeps one live line per running entry, redrawn in place below the printed lines:

```
✓ examples/simple                                                    0.8s
⠹ examples/python-package  Resolved 42 packages in 12ms              2.1s
⠸ examples/docs            $ bake update -f                          0.1s
```

- A live line shows a spinner, the bold name, the dimmed last visible line of the entry's output (its command until it writes any; a `\r` progress line shows its last state, ANSI stripped) and the elapsed time. It is capped at 100 columns, stays 2 narrower than the terminal so that an echoed `^C` fits, and is cut with `…`, never wrapped.
- Inside a collapsing step the rows draw in the step's live area, each with up to 3 of its latest output lines under it (`ROW_LINES`), shared as a step batch's are; the line then keeps the command.
- With more running entries than terminal rows, the live lines end in `… N more running`; finished lines scroll away above.
- Redrawing is decided by `console.err.is_interactive`, not by whether it is a terminal: GitHub Actions forces a terminal for colour but is never interactive, and neither is a pipe or a file that `FORCE_COLOR` makes rich read as a terminal (a bake started by `ctx.run` or foreach with its output captured). `TTY_INTERACTIVE=0` turns redrawing off, and `TTY_INTERACTIVE=1` turns it on where the stream is not a terminal.
- Redrawing is decided at each use, from the stream `sys.stderr` is at that moment, and so are the colours. A live area starts no new frame in a capture that is swapped in and back out before the area ends; a frame already being drawn may still land there. A value set on `console.err.is_interactive` by hand wins until it is deleted.
- Ctrl-C kills the running entries' process trees, clears the live lines, shows the cursor and exits 130. A parallel batch waits up to 1 second after the kill for its commands to end, then exits even if some still run. SIGTERM does the same and exits 143.
- A command of a parallel batch that cannot start (`FileNotFoundError`) ends the batch: the other commands are killed before the error is raised. The batch waits for its commands in order, so it notices this only once every earlier command has ended.

What is printed, the same on a terminal and piped:

```
✓ examples/simple          0.8s
✗ examples/python-package  exit 3  0.4s
  │ out
  │ boom
✓ examples/docs            2.1s

✗ 2 passed, 1 failed  2.4s
  ✗ examples/python-package (exit 3)
```

- No start lines. One result line per entry when it ends, names padded to the longest one.
- A parallel entry's output is read line by line while it runs, stderr merged into stdout (`run_lines` in `bake/ui/run/main.py`), and kept. A failed entry's output follows its result line at once under a `│` gutter, in written order. On an interactive terminal a long line wraps with the gutter repeated; piped or in CI (GitHub Actions forces a terminal but is not interactive) it goes out whole.
- A `CliTask` with a `skip` reason never starts: its row reads `- name  skipped (<reason>)`, also under `--dry-run`. A sequential batch and a dry run print it in its declared place; a parallel batch prints it before every other row, since the other rows print as their entries end. MetaBakebook uses it for a SubBakebook without the Env.
- The summary counts passed, failed and skipped (never started after a fail-fast stop, or a `skip` reason), then lists the failed names (`✗ name (exit N)`) and the names a fail-fast stop never started (`- name (not started)`). A task with a `skip` reason has its own row, so the list leaves it out. A stepped command's tally also counts warned steps, and its skipped count includes the steps that returned `Skip`.
- `--dry-run` prints `● name  $ command` per entry and no summary.
- A sequential batch prints `● name  $ command` before each entry and its result line after; the entry's raw output goes straight to the terminal in between (not captured, not changed, so prompts, colours and progress bars still work, and a failure is not printed twice). Then the same summary.

```
● examples/simple  $ bake setup-dev
...raw output, untouched...
✓ examples/simple  3.2s
```

`SequentialCliTaskRunner(tasks, collapse=True)` shows each entry as the parallel live line (with `$ command`) and an 8-line output window below it; a passing entry collapses to its result line, a failed one keeps its output under the gutter. It runs the captured path with one worker, so `stream=False` is rejected with it. Without an interactive console it streams like the default.

`SequentialCliTaskRunner(tasks, stream=False)` runs the entries one at a time in the parallel look instead: output read and kept, no start lines, one result line per entry, a failed entry's output under the gutter. Use it when order matters but the output does not; keep the default `stream=True` for prompts and for output you want to watch.

Runner options:

| Option                | Runner                                   | Effect                                                                                                      |
| --------------------- | ---------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `dry_run`             | both                                     | print one `●` start line per entry, run nothing, no summary                                                 |
| `fail_fast`           | both                                     | start no entry after a failure; running ones finish                                                         |
| `show_summary`        | both                                     | `False` drops the summary; a failure still exits 1                                                          |
| `max_workers`         | parallel                                 | entries run at once (default: CPU count, capped at batch size)                                              |
| `show_fail_output`    | parallel, sequential with `stream=False` | `False` keeps a failure to its one line                                                                     |
| `show_success_output` | parallel, sequential with `stream=False` | print a passing entry's output like a failed one's                                                          |
| `stream`              | sequential                               | `False` captures output and prints the parallel look, one entry at a time; the two `show_*` options need it |
| `collapse`            | sequential                               | show an 8-line output window per running entry, collapsed on a pass; needs `stream=True`                    |

The runners own processes, threads, fail-fast and the exit code; they send events (`EntryStarted`, `EntryWrote`, `EntryEnded`, keyed by the entry's index so names may repeat, times in seconds since the batch started) to `BatchDisplay` (`bake/ui/run/display.py`), which decides what is printed (`apply`, `summary`, `dry_run`) and what the live lines are (`frame(width, height, now)`). The runner draws `frame` with Rich `Live` only on an interactive console.

### Shared look (`bake/ui/look.py`)

Pieces the batch display and the console helpers share:

- `MARKS`: one mark per meaning, `ASCII_MARKS` when the console's encoding has no Unicode (`supports_unicode()`, the rule `console.ARROW` follows): `●` (`*`) an entry or a step starts, `✓`/`✗` (`+`/`x`) a result, `!` a warning, `❯` (`>`) a shell command, `│` (`|`) gutter of captured output and of an editable block in `bake mc view`, `┌`/`└` (`/`/`\`) the frame around that block, `←` (`<-`) points at the name of an inline one.
- `format_duration(seconds)`: `0.8s`, `1m05s`.
- `result_line(name, exit_code, seconds, name_width=..., name_style=..., status=..., state=..., note=..., note_style=..., indent=...)`: `✓ name  time`, `! name  time`, `- name  note  time` or `✗ name  exit N  time`; `name_style` is `bold`, or `dim` for a command inside a step. `state` is a word in the mark's colour, printed in place of `exit N` (`✗ name  failed`, `✓ name  cached  note`). Leave out `seconds` for a row with no time.
- `total_line(name, said, exit_code, seconds, status=...)`: `✓ name  3 refreshed, 1 kept  time`, the counts in the normal colour; a failed one has the `✗` and no `exit N`. An empty name, as a batch has, starts the line at the counts.
- `start_line(name, command, name_width=..., note=...)`: `● name  $ command`; `command=None` prints `● name`, then the `note` if there is one.
- `gutter_block(lines)`: captured output under ` │`; `GutterLine` wraps on an interactive terminal and goes out whole otherwise. `whole_line(line)` and `group_block(name, lines)` print held output with no gutter.
- `print_lines(console, lines)`: prints them, with every style dropped on a no-colour console.
- `defuse_commands(text)` puts `│` before each line GitHub Actions would run as a command (`::name::`, an indent does not stop it) and, in GitHub Actions only, writes `##[` as `## [`, since GitHub runs the old `##[name]` form anywhere in a line, a gutter line too; only the value of an `::add-mask::` line keeps it. `escape_command_data(text)` keeps text inside the one command line bake prints. The message helpers, `cmd`, `block`, `script_block` (in GitHub Actions only), `print_lines`, `line`, `text`, `row`, `details`, `total`, `echo_rendered` and the summary call `defuse_commands` themselves; `console.echo` prints its text as given.
- Print bake's own lines with `console.text(text)`, and a table with `console.echo_rendered(renderable)`, which goes to stdout. `tests/unit/bake/ui/test_guarded_prints.py` fails on a raw print of outside text and lists the allowed ones, each with its reason.

Names are bold; commands and times are dimmed; a note is dimmed, or yellow in a warned row; `exit N` is red; the spinner is blue; the counts of a total have the normal colour, and the output a summary repeats is behind the gutter.

### Waiting on one slow thing (`bake/ui/run/waiting.py`)

`waiting(name, command=None, name_width=0, animated=True, start_row=True, result_row=True)` shows a spinner on stderr while its body runs, then one result row in its place. Pass `animated=False` when the body may ask for input: a plain start row then prints instead of the spinner.

```python
with waiting("DB_PASSWORD", "fnox get DB_PASSWORD") as wait:
    fetch()
    wait.note = "refreshed"
```

- Without an interactive terminal, and inside a collapsing step, it prints `● name  $ command` in place of the spinner. With `start_row=False` it prints nothing there.
- An exception, Ctrl-C included, ends it in `✗ name  failed` (`interrupted` for Ctrl-C) and passes on. Set `wait.state` first for another word. The exception's text is never printed.
- Set `wait.shows_row = False` to print the row yourself after the block, with `wait.seconds`. An exception still prints one, unless you pass `result_row=False`.
- Leave the block before a prompt, and run commands inside it with `echo=False`.

### Rows, details and a total

Use them for a command that reports on several items in its own code: one row per item, details under a row, and a total that closes the list. A command built from `ctx.step` or a batch has its rows already.

```python
started = time.monotonic()
for name in names:
    with waiting(name, f"npm view {name}") as wait:
        wait.note = check(name)
console.total("check", f"{len(names)} checked", seconds=time.monotonic() - started)
```

All of them print to stderr. Pass `stderr=False` for the command's answer, such as the rows of `check-deploy` and `clean`, and give a row's details the same stream.

- `waiting` prints the row of an item that waits. For one that does not, call `console.row(name, note, status=..., state=..., seconds=..., name_width=...)`. `status` is `passed`, `warned`, `skipped`, `failed` or `planned`. `state` is a word in the mark's colour, `failed` for a failed row that names none. A `planned` row has the `●` and shows no `state` or `seconds`.
- `console.details(text_or_lines)` prints a text, or several, under the last row, in the gutter: the cause of a failure, or a hint.
- `console.error(message, cause=...)` takes a text or an exception. It ends the error in the first line of the cause, so a GitHub annotation names it. A longer cause also prints in full in the gutter, and always goes where the message goes. With `cause`, the message prints as written, so `markup`, `highlight` and `emoji` have no effect.
- `console.total(name, said, status=..., seconds=...)` prints an empty line, then the total. `status="planned"` gives a dry run its `●`, and no time.
- `console.text(text)` prints any other line, such as a hint or a `Text` you built. It goes to stderr, reads no markup and is guarded. `console.echo` goes to stdout, reads markup and prints its text as given, so use `echo` for the command's answer.
- `with console.guarded_stderr():` guards what other code writes to stderr, such as a traceback, in GitHub Actions. Elsewhere it goes out as written.

### Respect NO_COLOR Environment Variable

Single gate: `bake_settings.colors_enabled()` in `bake/utils/settings.py`,
and `environment.allows_colors` in `bake/utils/environment.py` for `run()`, which loads no settings.
False is absolute (no color anywhere); True only permits — per-call knobs
(console `no_color=`) can still opt out. Field
`bake_settings.no_color` is a sticky off-switch (env/.env at startup);
the live env read keeps runtime changes working.

The console module applies the gate at console construction (whether the stream takes colour is decided at each print):

- Colors enabled: marks (`✓`, `!`, `✗`, ...) and a `prefix` label are coloured
- NO_COLOR set (non-empty, per no-color.org): marks stay as they are, without colour or bold; only a label you pass yourself (`prefix`, `info(label=...)`) gets brackets, e.g. `[DEPLOY]`
- Empty string counts as unset

Child processes: `run()` adds `FORCE_COLOR` and `CLICOLOR_FORCE` only for
live output on a terminal or in GitHub Actions, never for a capture or a
file. It adds nothing else but the internal `_BAKE_NESTED`. A command whose
output bake parses gets `PLAIN_OUTPUT_ENV` (`bake/ui/run/main.py`)
when an inherited force variable would colour it. See
`_prepare_subprocess_env` in `bake/ui/run/main.py`.

---
