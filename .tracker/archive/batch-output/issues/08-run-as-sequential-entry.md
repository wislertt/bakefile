# 08: A shell command of `ctx.run` looks like a sequential entry

Status: ready-for-human

Blocked by: 07

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 64 to 66 and 75; the Implementation Decision on a single shell command.

**What to build:** `ctx.run` shows one shell command as a one-entry sequential batch with no summary, keeping `❯` for its start line. Look B of the review on 2026-11-30.

```
⠹ uv sync  0.4s                     ← interactive terminal, until the first output
❯ echo resolving; sleep 0.3; echo built
resolving
built
✓ echo resolving; sleep 0.3; echo built  0.4s
✓ uv sync  1.2s                     ← a quiet command: spinner, then one line
✗ echo 'resolving deps'; sleep 0.8; echo 'error: no solut…  exit 1  0.9s
  │ resolving deps                  ← stream=False failure
  │ error: no solution found
```

- [x] The name in the result line and spinner is the command's first line (redacted when `redact`), cut to fit the terminal
- [x] Streamed on an interactive POSIX terminal with stdout a terminal: spinner until the first output, then `❯ cmd` and the raw output through the pty relay; a quiet command prints no `❯` line
- [x] Streamed elsewhere (piped, CI, Windows, redirected stdout): `❯ cmd` first, output as today
- [x] `stream=False`: spinner on an interactive terminal, `❯ cmd` first elsewhere (so a CI log shows what is running); a failure prints its output under the `│` gutter after the result line, unless `redact`
- [x] Every command ends with `✓ cmd  time` or `✗ cmd  exit N  time`, also with `check=False`
- [x] `echo=False` prints nothing, except the result line (and captured output) of a `check=True` failure, as today
- [x] `dry_run` prints `❯ cmd` only
- [x] The run path and the sequential runner share the spinner check and live frame
- [x] Unit tests at the run seam cover the pass, both failures, `check=False`, `echo=False` and the spinner path
- [x] The `run` and `run-fail` scenes run for real on a terminal and piped, with the output under Comments; `tmp_run_look_demo.py` deleted
- [x] `src/bake/ui/README.md` describes the new look

## Comments

Built in `src/bake/ui/run/main.py`: `_RunView` drives a one-entry `BatchDisplay` (`Entry.command` may now be `None`, so the spinner line shows the name alone). It starts the spinner or prints `❯ cmd`, hands `on_first_output` to the pty relay (`_run_with_split`) when it spins on a streamed command, and prints the result line (and the gutter for a captured failure) after the run. `_check_exit_code` now only logs and raises. `_run_with_temp_file` became `_temp_script`, a context manager yielding the argv, so the shebang and Windows multi-line path runs through the same view instead of a nested `run(echo=False)`. `_can_spin` and the `Live` setup moved to `main.py` and `LiveFrame` to `display.py`, shared with `SequentialCliTaskRunner`.

Changed from the ticket text on review of the real run: with no spinner, `stream=False` prints `❯ cmd` first too, so a CI log shows what is running while a captured command works.

Known limit: a `stream=False` failure shows stdout then stderr, not written order, since `run()` captures them on two pipes.

Real runs, `bake console-demo run` and `run-fail` (`run-fail` now also plays a `stream=False, check=False` failure first). Pty via `script -q /dev/null`, ANSI stripped, spinner frames trimmed:

```
$ bake console-demo run
⠋ echo resolving; sleep 0.3; echo built                                     0.0s
❯ echo resolving; sleep 0.3; echo built
resolving
built
✓ echo resolving; sleep 0.3; echo built  0.5s
⠇ sleep 0.8                                                                 0.8s
✓ sleep 0.8  1.0s

$ bake console-demo run-fail       # exit 3
⠴ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…              0.6s
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…  exit 3  0.6s
  │ out
  │ out again
  │ warning: lockfile is stale
  │ error: boom (from stderr)
⠋ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…              0.1s
❯ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2; echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3
out
warning: lockfile is stale
out again
error: boom (from stderr)
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…  exit 3  0.7s
```

Piped (`| cat`):

```
$ bake console-demo run
❯ echo resolving; sleep 0.3; echo built
resolving
built
✓ echo resolving; sleep 0.3; echo built  0.4s
❯ sleep 0.8
✓ sleep 0.8  0.9s

$ bake console-demo run-fail
❯ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2; echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…  exit 3  0.6s
  │ out
  │ out again
  │ warning: lockfile is stale
  │ error: boom (from stderr)
❯ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2; echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3
out
warning: lockfile is stale
out again
error: boom (from stderr)
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…  exit 3  0.6s
```
