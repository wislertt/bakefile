# 09: `collapse=True` shows a live output window that collapses on a pass

Status: ready-for-human

Blocked by: 08

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), story 76; the Implementation Decision on collapse.

**What to build:** A streamed shell command or sequential entry that shows its latest output live, like `docker build`, and leaves one line behind on a pass.

```
⠹ docker build -t app .  12.3s
  │ #7 [3/5] RUN pip install -r requirements.txt
  │ #7 1.2 Collecting fastapi
  │ #7 2.0 Downloading starlette-0.41.0-py3-none-any.whl

✓ docker build -t app .  48.2s          ← pass: the window is gone
✗ docker build -t app .  exit 1  20.1s  ← fail: full output under the gutter
  │ ...
```

- [x] `collapse: bool = False` on `run` (and `ctx.run`, `run_script`, `run_uv` through their kwargs) and on `SequentialCliTaskRunner`; `collapse=True` with `stream=False` raises `ValueError`
- [x] On an interactive terminal: output read line by line (stdout and stderr on two pipes, in arrival order), the last 8 lines under the spinner, fewer on a short terminal, long lines cut; a `\r` progress line shows its last state
- [x] A pass leaves only the result line; a failure leaves the result line and the full output under the `│` gutter
- [x] Without an interactive terminal it streams as `collapse=False` does
- [x] `capture_output=True` returns stdout and stderr apart, as without `collapse`
- [x] Unit tests at the run and runner seams cover the window, the pass, the failure and the fallback
- [x] `run-collapse`, `run-collapse-fail` and `sequential-collapse` scenes; `sequential-compact` and `sequential-compact-fail` renamed `sequential-captured` and `sequential-captured-fail`
- [x] Docs: `src/bake/ui/README.md` and the `run` docstring

## Comments

Built: `BatchDisplay(window=N)` draws the last N output lines (` │`, dimmed, cut with `…`, `\r` at its last state, `height - 2` rows at most) under each live line, which keeps `$ command` instead of the last output line. `run()` takes `_run_collapsed` (two pipes, reader threads feeding `EntryWrote`) when `collapse` and `console.err.is_interactive`; no pty is needed, so it works on Windows too. `SequentialCliTaskRunner(collapse=True)` runs the captured path with one worker and a window display; elsewhere both stream as without `collapse`.

Changed from the ticket text:

- stdout and stderr stay on two pipes, so `capture_output=True` returns them apart, the same as on CI where `collapse` falls back. A merged `stdout` would differ between a terminal and CI.
- A collapsed failure shows its result line and output also with `echo=False` or `check=False`: the output was only ever in the window. A pass with `echo=False` prints nothing.
- `run_script(collapse=True)` names the window by the title, not the script's first line. `run_uv(collapse=True)` defaults to `stream=True` instead of raising.
- Added `sequential-collapse-fail` beside the three scenes.

Also in this change, the CI failure in [wislertt/bakefile actions run 46456248095](https://github.com/wislertt/bakefile/actions/runs/46456248095/job/141979950638) (`TestParallelCtrlC`, macOS 3.11): macOS may deliver SIGINT to a worker thread, and the main thread, blocked in `future.result()`, ran the handler only when an entry ended. Reproduced locally (3 of 15 runs waited out the 5s timeouts). The main thread now waits in 0.1s slices (`_wait_interruptibly`, and `_wait_proc`/`_join` in the collapse path), so a real Ctrl-C on macOS no longer waits for an entry either. 40 of 40 runs then passed fast.

Checks: ruff, ty, unit suite 3445 passed, `bake console-demo all` piped passes. New tests: `TestWindow` (test_display), `TestRunCollapse`, `TestCollapseThroughWrappers`, `TestWaitInSlices` (test_run), `TestSequentialCollapse` (test_batch).

Real runs on a pty (rendered with pyte):

```
$ bake console-demo run-collapse          # mid-run, then the end
⠸ for i in $(seq 1 16); do echo "step $i/16: building module_…              1.4s
  │ step 1/16: building module_1
  ...
✓ for i in $(seq 1 16); do echo "step $i/16: building module_…  3.0s
✓ sleep 0.6; for i in 1 2 3; do printf '\rprogress %s/3' $i; …  1.7s

$ bake console-demo run-collapse-fail     # exit 3
✗ for i in $(seq 1 12); do echo "step $i/16: building module_…  exit 2  2.3s
  │ step 1/16: building module_1
  ...
  │ step 12/16: building module_12
  │ error: module_12 failed to compile
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2;…  exit 3  0.7s
  │ out
  │ warning: lockfile is stale
  │ out again
  │ error: boom (from stderr)

$ bake console-demo sequential-collapse   # mid-run
✓ examples/quiet           1.0s
✓ examples/simple          1.3s
✓ examples/python-package  1.3s
✓ examples/docs            1.7s
⠧ examples/long            $ for i in $(seq 1 16); do echo "step $i/16: …   2.3s
  │ step 5/16: building module_5
  ...
  │ step 12/16: building module_12
```

Piped, `run-collapse-fail` prints `❯ cmd`, the raw output and the `✗` line, as without `collapse`.
