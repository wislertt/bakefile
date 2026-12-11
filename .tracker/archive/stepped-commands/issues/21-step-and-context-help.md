# Step and context help in the plan

Type: task
Status: resolved
Blocked by: 19

[Step descriptions in the plan](09-step-descriptions-in-the-plan.md). The drawn table in that ticket is the target.

## What to build

`--plan` says what a step is for: a step or context takes a one-line `help=`, and the plan prints it in a last `HELP` column, wrapped, never cut.

- `Step` gains an optional `help=`, default none; the typed step subclasses inherit the field. One plain line; a newline is a `ValueError` where the step is written; `""` is the same as none; printed literally. The convention follows a command's `help=`: a short phrase that starts with a verb, with no full stop.
- The `HELP` column is last, after `SELECTED`, present only when some step or context has a text, like the `LOCK` column; a row without one is blank there. `plan_rows` in `tests/utils/stepped.py` asserts the header is exactly the six words it knows, so the new column updates it and its callers (`test_lint_checkpoints.py`, `test_factory.py`).
- A text too wide for the terminal wraps inside the column at word breaks, with nothing cut, the parallel bracket carried through the extra lines and an unselected row's extra lines dimmed. Not a terminal, each text stays on one line, so a CI log has one row per step. The column is never narrower than about 20 characters. (The plan's renderer has no width handling today; the wrapping is the new work.)
- It shows nowhere else: not on a run row, in the tally, in the "matches no step" error or in `--help`. Code reads it as a field of the step.
- `replace(name, run=...)` keeps the text; when the new `run` does something else the same call passes `help=`, and `replace(name, help=None)` clears it. No warning, no reset.
- A context takes a text under the same rules; it shows on the `open` row, the `close` row stays bare. A phase takes none.
- A join carries every text unchanged. The phase prefix is all that says which member command a step comes from: no member column, no member name in the text.

## Acceptance criteria

- [x] The plan shows the `HELP` column only when a text exists; the drawn table in the ticket renders as shown
- [x] Wrapping holds on a narrow terminal: word breaks, the bracket carried, dimming on unselected rows; non-terminal output stays one line per row
- [x] A newline in a `help=` raises where the step is written
- [x] `replace` keeps, overrides and clears a text; a context's text is on the `open` row only
- [x] A joined plan carries the texts unchanged, with the prefix as the only member marker

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- `Step.help` and `PhaseContext.help` are checked in `__post_init__` (`_one_line_help` in `steps.py`): any line break `str.splitlines` knows raises `ValueError`, and `""` is stored as `None`, so code reads `steps[name].help is None` for both.
- `SteppedPlan.show` wraps only when `console.out.is_interactive`, so a pipe and GitHub Actions (a forced terminal that is not interactive) keep one row per step; it prints with `soft_wrap=True`, so rich never wraps a row itself. The column is at least 20 characters (`_MIN_HELP_WIDTH` in `step_runner.py`); a word longer than the column stays whole.
- An unselected row's wrapped lines dim only the text; the carried bracket stays blue, as on the row itself. An `open` row's wrapped lines are never dimmed.
- `plan_rows` in `tests/utils/stepped.py` accepts the six-word header with or without `HELP` and ignores the text, so ticket 24's texts leave its callers as they are.
- Docs: the field table, the `replace` line, the "The plan" list and the "Contexts" list of `docs/site/bakelib/stepped-commands.mdx`. The naming rule in `spaces.mdx` "Step size and names" is left to ticket 24.
