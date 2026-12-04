# 07: A failed shell command of `ctx.run` ends with a `✗` line

Status: resolved

Blocked by: 03

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 64 to 66 and 71 to 74; the Implementation Decision on a single shell command.

**What to build:** A shell command run by `ctx.run` that fails is never silent: it ends with `✗ cmd  exit N  time`, in the shared result line from ticket 03. A passing one prints nothing extra.

- [x] `ctx.run` still prints `❯ cmd` before the shell command and streams its raw output as today
- [x] A pass prints no extra line
- [x] A failure ends with `✗ cmd  exit N  time`, for streamed and captured output alike, using the elapsed time the run already measures. A redacted command shows as redacted in that line too
- [x] The failure exits with the shell command's exit code, as today
- [x] Unit tests at the existing run seam cover the pass, the streamed failure and the captured failure
- [x] `run` (a pass) and `run-fail` scenes added to the `console-demo` group, run for real on a terminal and piped, with the output under Comments

## Comments

Built in `src/bake/ui/run/main.py`: `_check_exit_code` prints the shared `result_line` (stderr) after a failed shell command with `check=True`, streamed or captured, using the elapsed time `run` already measured. The old captured-failure message (`Command X failed with exit code N`, cut at 50 characters) is replaced by the `✗` line; a captured failure still dumps its output first. A multi-line script shows its first line and `…`. The temp-file path (shebang scripts) now passes the display string and `redact` through, so its `✗` line (and debug log) shows the script or `<redacted>`, not the temp file path.

Real runs, `bake console-demo run` and `run-fail` (pty via `script -q /dev/null`, ANSI trimmed; piped is identical without ANSI):

```
$ bake console-demo run            # exit 0
❯ echo resolving; sleep 0.3; echo built
resolving
built

$ bake console-demo run-fail       # exit 3
❯ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2; echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3
out
warning: lockfile is stale
out again
error: boom (from stderr)
✗ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; sleep 0.2; echo 'out again'; echo 'error: boom (from stderr)' >&2; exit 3  exit 3  0.6s
```

On the pty the `✗` and `exit 3` are red, the command bold (the shared result line bolds the name) and the time dim.
