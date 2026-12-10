# `--include` adds to the tier selection, and `--no-tiers` starts from no steps

Not built yet: [ticket 17](../../.tracker/active/stepped-commands/issues/17-selection-include-adds-no-tiers.md) builds it and folds this ADR into ADR 0013.

Today `--include NAME` replaces the tier selection: it runs exactly the named steps, and `-s`, `-f`, `--tier` and `-a` next to it do nothing. The word reads as "add this" while the flag means "only this", and "the default tier plus one more step" cannot be said at all. This matters before `build` and `deploy` become stepped commands whose CI jobs run one step each.

## Decision

**The tiers pick a base, `--include` adds steps, `--exclude` removes steps.** A run selects the steps of its selected tiers, plus every step an `--include` names, minus every step an `--exclude` names. `--exclude` wins over both. A step named by `--include` still runs whatever its tier, as ADR 0013 says, and the tier flags next to it now keep their meaning: `bake lint --include clippy` runs the fast steps and `clippy`.

**`--no-tiers` (`-n`) empties the base.** `bake deploy --no-tiers --include upload` runs exactly `upload`. It works on a command without tiers too, where it means "start from no steps". It cannot be used with `-s`, `-f`, `--tier` or `-a`, and with no `--include` it is an error, since it selects nothing.

**`-n` after the command is not the dry run.** Global options end at the first argument, so `bake -n lint -n` is a dry run of the steps `--no-tiers` leaves, as `-v`, `-f` and `-c` already mean one thing before the command and another after it. A mistyped `bake deploy -n` hits the empty-selection error, whose line says where the dry run flag goes. The two rules are kept together: the mistake is safe only while an empty selection is an error.

**A step declares no need.** `after=` is an order, never a need, and no selection flag runs a step because another waits for it. A step run without the artifact it reads fails with one line that names the command to run first.

## Consequences

- A breaking change with no alias, since `--include` keeps its name: `bake update --include uv-upgrade` now runs every upgrade. It ships in the beta, named in the release notes.
- The tally counts as "not run" every step the tiers left out and `--include` did not add back, so a `--no-tiers` run says it skipped part of the work. An excluded step stays uncounted.
- `--plan` no longer says that include picks the steps: its tier line shows the selected tiers, all of them unselected under `--no-tiers`.
- "Only this step" takes two flags. Every case found so far is a CI line written once.

## Considered Options

- **Strict `--include` plus `--also NAME` for the additive case.** Rejected: two flags whose names both read as "add".
- **`--only NAME` for the strict case.** Rejected: a second way to pick a base beside the tiers, and it leaves `--only x --include y` to explain. `--no-tiers` keeps one model.
- **`--from NAME` and `--to NAME`, a range cut of the plan.** Rejected: too much for the two cases it served, resuming after a failure and stopping early, which `--include` and `--exclude` with globs cover. It would also have selected by position in the order, which ADR 0013 keeps apart from selection.
- **`--resume`, where bake remembers the last failed step.** Rejected: it needs state saved between runs, which a stepped command has none of.
- **A `needs=` field, or `--include` running what a step waits for.** Rejected: the upload-once job runs `upload` on a `dist/` another job built, and running `build` first would wipe it.
- **An error for tier flags next to `--include`.** No longer needed: they combine.
- **Long form only for `--no-tiers`.** Rejected: `-n` after the command is free, and the flag is typed by hand in the development loop.
