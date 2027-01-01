# Stepped commands order steps by phases, and the builders return a `Steps` collection

`bake lint`, `bake setup-dev` and `bake update` were hard to change: a repo copied a parent method's body or used one of four fixed-spot hooks. They are now **stepped commands**: named steps a repo changes by name through one builder per command (`_get_lint_steps()`, `_get_setup_dev_steps()`, `_get_update_steps()`). The model must be easy for any bakebook that adds its own stepped command, not only for bakelib's three.

## Decision

**Order comes from phases in series, and `after=` inside one.** A command may declare named phases, and a step names its phase with `at=`. Every step in a phase starts after every step of the earlier phases has finished. A child places a step by phase alone, without knowing the parent's last step, and may add phases of its own. A phase is a span that holds steps, not a point.

**Inside a phase, declared order, unless a step writes a wait.** `after=` names steps the step waits for, and a wait only holds a step back: every step keeps its declared place. `extend` adds waits to an existing step, so a child changes a parent's step without replacing it. A step has no `before=`.

**A step runs alone unless it says `parallel=True`.** A forgotten flag costs speed, never two tools writing one file. The one lock is the **machine lock**, shared by every bake process of the user, because `bake foreach` runs one process per SubBakebook.

**Tier decides whether a step runs; phase decides when.** Neither sets the other: `managed-content-lock` is a project-tier step that must run in update's `pre`. A command declares its tiers in order and a required default tier, and a child adds a tier next to an existing one, so a tier the parent adds in a later release stays. Phases do not select. One command differs: bakelib fills the tiers of `deploy` from its phases, and they stand for CI jobs, not for fast to slow.

**The tiers pick a base, `--include` adds steps, `--exclude` removes them.** A run selects the steps of its selected tiers, plus every step an `--include` names whatever its tier, minus every step an `--exclude` names: `--exclude` wins. The tier flags keep their meaning next to `--include`, so `bake lint --include clippy` runs the fast steps and `clippy`. `--no-tiers` (`-n`) empties the base, on a command with tiers and on one without: `bake deploy --no-tiers --include upload` runs exactly `upload`. It takes no tier flag, and with no `--include` it is an error, since it selects nothing.

**`-n` after the command is `--no-tiers`; before it, the dry run.** Global options end at the first argument, as `-v`, `-f` and `-c` already mean one thing before the command and another after it. A mistyped `bake deploy -n` hits the empty-selection error, whose line says where the dry run flag goes. The two rules are kept together: the mistake is safe only while an empty selection is an error.

**A step declares no need.** `after=` is an order, never a need, and no selection flag runs a step because another waits for it. A step run without the artifact it reads fails with one line that names the command to run first.

**`before=` places tiers and phases, never steps.** Tiers and phases are positions in one ordered list, so "before `fast`" says only where a name goes, and it is the only way to add one ahead of the first. A step's `before=` would be a wait kept on another step, which is what the `extend` rule above avoids.

**Remove, rename and reorder are a rebuild, not operations.** A child that needs them builds a new collection from the parent's steps with its own tiers, phases and default tier. A parent step left on a tier or phase the rebuild dropped fails at placement with its name, so a rebuild never loses a step silently.

**CI runs `bake lint --all-tiers`, and `--help` names no tier.** CI must run every check whatever tiers a bakebook added, and `--slow` reaches only one tier above the default. The help of the tier options is written once for every bakebook, so it points to `--plan`, which shows the bakebook's actual tiers.

**The builders return `Steps`, a named collection, not a dict or a list.** It changes only through `add`, `replace`, `remove` and `extend`, each of which raises on the wrong name. ADR 0011 chose a list for zerv flow jobs because position is their whole placement; a step's placement is its phase, so what a child needs is a name that fails when wrong, which a dict cannot give (`steps[name] = step` both adds and replaces). The type had to be chosen now: a named return type cannot be added later without breaking every override's annotation.

**A step reports its outcome by what it returns.** `Skip` or `Warn`; anything else, `None` included, is a pass, and a failure raises. A step that never applies to a kind of repo is left out of the collection, so `--plan` shows only what can run.

**Stepped commands are a `bake` feature, and Spaces ship commands built on it.** A stepped command needs only a Bakebook and its `ctx`, never a Space, so `stepped_command`, `Step` and `Steps` import from `bake`, as `command` does. bakelib keeps only what its Spaces ship on the engine: `lint`, `setup-dev` and `update`, with their step types, phases, tiers and steps.

## Consequences

- A step renamed or removed upstream stops every builder that names it with an error. Placing by phase names no other step, so the docs prefer it to `after=`.
- The tally counts as "not run" every step the tiers left out and `--include` did not add back, so a `--no-tiers` run says it skipped part of the work. An excluded step stays uncounted.
- "Only this step" takes two flags. Every case found is a CI line written once.

## Considered Options

- **"Checkpoint" as the name**, until 2026-12. Rejected: it read as a point, and a joined command made it a span that holds steps.
- **Priority numbers with named stages (`LintStage.FORMAT + 5`)**, this ADR's first version. Rejected: a child had to know the parent's numbers, anchors sat "five below" their stage by convention, and a plain bakebook's own command needed an `IntEnum` to start.
- **Named edges only, no phases.** Rejected: a step must name another step, and a Space never knows a sibling's steps, so "before any formatter" could not be written.
- **`before=`, or a handle (`steps.step("push").add_after(...)`).** Rejected: reverse edges make a step's waits live on other steps; `extend` keeps them on the step.
- **Insert by list position.** Rejected: a second ordering beside phases, and it breaks when the named neighbour moves.
- **Selecting by phase (`--phase`).** Rejected: it mixes what runs with when.
- **A bare dict, a dict subclass, dict helpers, or a list.** Rejected for the silent add-or-replace above.
- **An explicit `Pass()` or an `on_fail=` policy.** Rejected: `None` already passes, and `Warn` says it where the failure is handled.
- **Replacing the whole tier tuple to add a tier.** Rejected: the child restates the parent's tiers, and a tier the parent adds in a later release silently disappears from the child.
- **`remove`, `rename` and `reorder` operations for tiers and phases.** Rejected: each needs its own rules for the steps on the changed name, and they are rare. A rebuild covers all three, and its placement check names any step it would lose.
- **A reserved `--tier all`.** Rejected: it takes a name a project could want for a tier, and mixes picking tiers exactly with picking every one. `--all-tiers` is its own flag.
- **Keeping `bake lint --slow` in CI.** Rejected: it selects one tier above the default, so a tier a project adds above `slow`, or a default moved to an added tier, leaves checks out of CI without a sign.
- **Tier names in `--help` read from the steps builder.** Rejected: the help comes from the command's signature, written once in bakelib, so naming a bakebook's tiers would mean running its builder on every `--help`, and a broken builder would break help. `--plan` already shows the tiers.
- **A strict `--include` that replaces the tier selection**, until 2026-12. Rejected: the word reads as "add this" while the flag meant "only this", "the default tier plus one more step" could not be said, and the tier flags next to it did nothing. It changed meaning with no alias.
- **A strict `--include` plus `--also NAME` for the additive case.** Rejected: two flags whose names both read as "add".
- **`--only NAME` for the strict case.** Rejected: a second way to pick a base beside the tiers, and it leaves `--only x --include y` to explain. `--no-tiers` keeps one model.
- **`--from NAME` and `--to NAME`, a range cut of the plan.** Rejected: too much for the two cases it served, resuming after a failure and stopping early, which `--include` and `--exclude` with globs cover. It would also select by position in the order, which this ADR keeps apart from selection.
- **`--resume`, where bake remembers the last failed step.** Rejected: it needs state saved between runs, which a stepped command has none of.
- **A `needs=` field, or `--include` running what a step waits for.** Rejected: the upload-once job runs `upload` on a `dist/` another job built, and running `build` first would wipe it.
- **Long form only for `--no-tiers`.** Rejected: `-n` after the command is free, and the flag is typed by hand in the development loop.
