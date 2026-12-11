# Selection: `--include` adds, `--no-tiers` starts from none

Type: task
Status: resolved
Blocked by: 15, 16

[Selection beyond tiers](02-selection-beyond-tiers.md), implementing ADR 0025 (already written on this branch). The prototype's runner in `join.py` on `prototype/stepped-commands` shows the additive `--include` and `--no-tiers`.

## What to build

A CI line like `bake deploy --no-tiers --include upload` runs exactly the named steps, and `--include` adds to the tier selection instead of filtering it. Every stepped command, shipped or hand-written, takes the same flags.

- The model: the tiers pick a base, `--include` adds steps to it whatever their tier, `--exclude` removes steps and still wins, `--no-tiers` (`-n`, Python argument `no_tiers=True`) starts from no steps on a command with tiers and on one without.
- `--no-tiers` cannot be used with `-s`, `-f`, `--tier` or `-a`. With no `--include` it is an error, exit code 2: `✗ --no-tiers selects no step. Add --include NAME, or for a dry run put -n before the command: bake -n deploy.`
- `-n` after the command is `--no-tiers`; before it, the dry run. The launcher stops reading global options at the first argument, as it does for `-v`, `-f` and `-c`. The docs state the two `-n` rules together.
- `-s`, `-f`, `--tier` and `-a` combine with `--include`; nothing is silently ignored.
- The tally counts as "not run" every step the tiers left out that `--include` did not add back; an excluded step stays uncounted. `--plan` shows every tier unselected under `--no-tiers` and drops its "--include picks the steps" line.
- `params.NoTiersOption` is exported; the decorator gains the eleventh shared option; `update` and `post-update` gain it in their hand-written blocks, `update` passes it on to `post-update`, and the comparison tests refresh.
- Breaking change, no alias or transition: `--include` changes meaning. Release-note line drafted (callers found when the ticket resolved: zerv's tests, bakefile's docs, tests and one shipped migration; no workflow in a local repo passes `--include`).
- The docs of the flags change on the stepped commands page.
- ADR 0025 folds into ADR 0013 as the selection rule, with its rejected options, and its file is deleted. Tickets 02 and 25 and the spec then point to ADR 0013.

## Acceptance criteria

- [x] `--no-tiers --include NAME` runs exactly the named steps, whatever their tier; the empty-selection error line matches the spec
- [x] `--include` adds to the tier selection; `--exclude` wins over `--include`; tier flags combine with `--include`
- [x] `bake -n lint` is still the dry run; `bake lint -n` is `--no-tiers`
- [x] The tally and `--plan` reflect the new selection; the counts match the spec
- [x] The decorator, `update` and `post-update` all take `--no-tiers`; the comparison tests pass

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- `--no-tiers` sits after `--all-tiers` among the shared options (`_shared_options`, `SteppedOptions`), and in the hand-written `setup-dev`, `update` and `post-update` blocks. `update` passes `--no-tiers` on to `post-update`.
- `plan_stepped_or_exit` now takes the command name first, so the empty-selection line names the real command (`bake -n ship`), not `deploy`. Both `--no-tiers` errors are checked before the builder runs.
- A step both outside the tiers and excluded still counts as "not run", as before: only a step the tiers kept and `--exclude` dropped is uncounted.
- The launcher needed no change; tests cover `bake -n deploy`, `bake deploy -n` and `bake -n deploy -n --include upload` through the real `bake` entry.
- Callers moved to `no_tiers=True` / `--no-tiers`: bakefile's tests (unit and `tests/integration/fixtures/bakelib/`), the `migrate-prettier-config` error line and the docs. zerv's tests still pass `include=` with `slow=1` and need `no_tiers=True` (and no `slow=1`).

Release-note line (breaking, no alias): `--include` now adds steps to the tier selection instead of replacing it, and `--exclude` still wins. To run only the named steps, add `--no-tiers` (`-n` after the command, `no_tiers=True` in Python): `bake setup-dev --no-tiers --include apply-migrations`. `-n` before the command is still the dry run.
