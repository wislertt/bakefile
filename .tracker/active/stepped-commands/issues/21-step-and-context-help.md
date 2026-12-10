# Step and context help in the plan

Type: task
Status: ready-for-agent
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

- [ ] The plan shows the `HELP` column only when a text exists; the drawn table in the ticket renders as shown
- [ ] Wrapping holds on a narrow terminal: word breaks, the bracket carried, dimming on unselected rows; non-terminal output stays one line per row
- [ ] A newline in a `help=` raises where the step is written
- [ ] `replace` keeps, overrides and clears a text; a context's text is on the `open` row only
- [ ] A joined plan carries the texts unchanged, with the prefix as the only member marker
