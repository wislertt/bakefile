---
status: accepted
---

# `bake -v` sets the log level; a command's own `-v` shows output

One number did two jobs: `bake -v` set the log floor and also unfolded step rows and the result lines of `ctx.step`, so seeing a step's output meant also turning on warning logs, and `bake lint -v` was an error. Now the global `bake -v` (`-vv`, `-vvv`) only sets the log level. A stepped command (`lint`, `setup-dev`, `update`) and `bake foreach` take their own `-v`, which shows everything inside, passing output included, down through a `bake foreach` a step runs. Folding no longer reads log verbosity anywhere, plain `ctx.step` included; a plain command that wants an output flag declares one. Two flags spelled `-v` are the price of keeping each to one meaning, and of `bake <cmd> -v` reading the way people type it.

## Considered Options

- **Keep one `-v` before the command, and make foreach follow it too.** Rejected: it keeps output tied to log noise.
- **A per-command flag with another name (`--show-output`).** Rejected: `-v` after the command is what people reach for, and no stepped command used it.
