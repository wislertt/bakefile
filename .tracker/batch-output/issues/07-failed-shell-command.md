# 07: A failed shell command of `ctx.run` ends with a `✗` line

Status: ready-for-agent

Blocked by: 03

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 64 to 66 and 71 to 74; the Implementation Decision on a single shell command.

**What to build:** A shell command run by `ctx.run` that fails is never silent: it ends with `✗ cmd  exit N  time`, in the shared result line from ticket 03. A passing one prints nothing extra.

- [ ] `ctx.run` still prints `❯ cmd` before the shell command and streams its raw output as today
- [ ] A pass prints no extra line
- [ ] A failure ends with `✗ cmd  exit N  time`, for streamed and captured output alike, using the elapsed time the run already measures. A redacted command shows as redacted in that line too
- [ ] The failure exits with the shell command's exit code, as today
- [ ] Unit tests at the existing run seam cover the pass, the streamed failure and the captured failure
- [ ] `run` (a pass) and `run-fail` scenes added to the `console-demo` group, run for real on a terminal and piped, with the output under Comments

## Comments
