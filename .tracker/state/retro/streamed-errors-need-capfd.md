# A test reads streamed tool errors with `capfd`

Label: Navigation
Seen: 2026-12-23

The error text of a tool that `ctx.run` streams goes to the file descriptor, so a test reads it with `capfd`, not `capsys`.

Fix: one bullet in `tests/README.md`: read the errors of a tool that `ctx.run` streams with `capfd`.
