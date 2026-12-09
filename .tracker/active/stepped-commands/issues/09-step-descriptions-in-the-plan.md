# Step descriptions in the plan

Type: grilling
Status: resolved
Blocked by: 03

## Question

Does a step take an optional description, and where does it show?

Raised by the developer on 2026-12-09 while working [Decorator and builder seam](01-decorator-and-builder-seam.md). A step has a name and no text today, and `--plan` is the only place a user finds step names.

Two things make the names matter more than before:

- [Selection beyond tiers](02-selection-beyond-tiers.md) has CI lines name steps (`bake deploy --no-tiers --include upload`).
- A joined command lists the steps of two commands in one plan, so a name alone says less about where a step comes from.

Decide:

- Whether `Step` gains an optional field for the text, and its name (`description=`, `help=`).
- Where it shows: a column of the `--plan` table, a line under each row, or only under `--plan -v`. The table already has up to six columns.
- Whether bakelib's own steps (lint, setup-dev, update) get one, or only steps whose name does not say enough.
- Whether `replace(name, run=...)` keeps a description that may no longer match what the step does.

Blocked by [Joining stepped commands](03-joining-stepped-commands.md): the layout of a joined plan decides where a description fits.

## Answer

Resolved on 2026-12-09 with the developer. A step takes an optional `help=`, and `--plan` shows it in a last column:

```python
Step(self._warning, at="report", help="Warn when the sync left jobs behind")
```

```
PHASE               STEP                 WAITS FOR  SELECTED  HELP
deploy:configure    open impersonation                        Act as the deploy service
                                                              account
                    cluster-credentials  -          yes
deploy:verify     ┌ rollout-api          -          yes       Wait for the api rollout
                  │                                           to finish
                  └ rollout-worker       -          yes
deploy:report       warning              -          yes       Warn when the sync left
                                                              jobs behind
```

No prototype was built: the table above is drawn by hand.

### Decisions

- **`Step` gains an optional `help=`**, default none. The naming rule stays the first tool, and the text is for what a name cannot carry (`warning`, which only reports on `sync-jobs`). `LintStep`, `SetupDevStep` and `UpdateStep` inherit the field.
- **The name is `help=`**, as on `@command` and `@stepped_command`: one line a user reads to choose what to run. `description=` was rejected, because it gives bake two words for one thing.
- **A text is one plain line.** A newline is a `ValueError` where the `Step` is written, as with `interactive` and `parallel` today. The text prints literally, with no markup. `""` is the same as none. No length limit is enforced. The convention follows a command's `help=`: a short phrase that starts with a verb, with no full stop.
- **It shows in a last `HELP` column of the `--plan` table**, after `SELECTED`. The column is present only when some step or context has a text, like `LOCK`, and a row without one is blank there. A line under each row was rejected: it doubles the table's height and breaks the brackets. Showing it only under `--plan -v` was rejected: a user looking for a name to include does not know to add `-v`.
- **It shows nowhere else**: not on a step's row in a run, in the tally, in the "matches no step" error or in `--help`. Code reads it as `steps[name].help`.
- **A text too wide for the terminal wraps inside the `HELP` column**, at word breaks, with nothing cut. The bracket of a parallel batch is carried through the extra lines, and the extra lines of an unselected row are dimmed. When the output is not a terminal, each text stays on one line, so a CI log has one row per step. The column is never narrower than about 20 characters: below that the terminal wraps the line itself. Cutting with an ellipsis was the first recommendation and was rejected: a cut text needs a flag to show the rest.
- **`replace(name, run=...)` keeps the text**, as it keeps every field that is not passed. When the new `run` does something else, the same call passes `help=`. `replace(name, help=None)` clears it. No warning and no reset.
- **A context takes a text too**: `add_context(name, create_context, phases=..., help=...)` and `replace_context(name, help=...)`, under the same rules. It shows on the `open` row, and the `close` row stays bare.
- **A phase takes none.** Its name shows once in its own column, with no cell beside it.
- **A join carries every text unchanged.**
- **The phase prefix is all that says which member command a step comes from.** No `MEMBER` column and no member command's name in the text. This answers what [Joining stepped commands](03-joining-stepped-commands.md) left to this ticket: a joined plan adds only the prefix and the `open` and `close` rows.
- **bakelib's own steps get a text only where the name is not a tool's name.** A step named for its tool (`ruff-format`, `oxfmt`, `ty`, `rustup`) needs none. A step named for a subject (`steering`, `locked-pins`, `claude-md-link`, `expired-migrations`, `install-dependencies`) gets one. A text on every shipped step was rejected: about sixty lines that repeat the name.
- **No new glossary term.** It is "a step's help", like a command's.

### What the spec must carry

- The plan's renderer has no width handling today: each column is as wide as its longest cell. Wrapping inside the last column is new work, with the bracket carried through and the dimming of an unselected row's extra lines.
- The rule for which steps get a text goes into "Step size and names" in `docs/site/bakelib/spaces.mdx`.
- One ticket adds the texts to the steps of lint, setup-dev and update.
- The docs of `replace` say to pass `help=` when the new `run` does something else.
- The field table of the stepped commands page and the list under "The plan" gain `help` and the `HELP` column.

### For the adoption seed

- Every step of `build`, `deploy` and `assert-deploy` is considered for a text under the same rule. The trials have names that need one: `warning`, `values-file`, `image-digest`, `credential-check`.
