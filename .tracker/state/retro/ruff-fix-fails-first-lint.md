# The first `bake lint` fails on a ruff auto-fix

Label: Tool economy
Seen: 2026-12-15
Missed: 0

`ruff-check` runs with `--exit-non-zero-on-fix`, so a run that only applied an import-order fix fails, and a second `bake lint` passes.
