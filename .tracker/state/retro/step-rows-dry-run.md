# `step_rows` returns nothing under `bake -n`

Label: Navigation
Seen: 2026-12-15
Missed: 0

Under `bake -n` a step row starts with `MARKS.start`, not an outcome mark, so `step_rows` in `tests/utils/stepped.py` returns nothing for a dry run; `tests/_docs/stepped-commands.md` does not say so.
