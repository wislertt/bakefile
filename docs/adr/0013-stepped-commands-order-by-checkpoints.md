---
status: accepted
---

# Stepped commands order steps by checkpoints, and the hooks return a `Steps` collection

`bake lint`, `bake setup-dev` and `bake update` were hard to change: a repo copied a parent method's body or used one of four fixed-spot hooks. They are now **stepped commands**: named steps a repo changes by name through one hook per command (`_get_lint_steps()`, `_get_setup_dev_steps()`, `_get_update_steps()`). The model must be easy for any bakebook that adds its own stepped command, not only for bakelib's three.

## Decision

**Order comes from checkpoints in series, and `after=` inside one.** A command may declare named checkpoints (lint: pre-format, format, check; setup-dev and update: pre, platform, tools, project, post). Every step of a checkpoint starts after every step of the earlier ones has finished. When a command has checkpoints, every step names one with `at=`; when it has none, `at=` is an error. A child places a step by checkpoint alone, without knowing the parent's last step, and may add checkpoints of its own with `add_checkpoint(name, before=... or after=...)`, first included. In update, `post` is also where the second bake process starts.

**Inside a checkpoint, declared order, unless a step writes a wait.** `after=` names steps the step waits for. Naming a step at an earlier checkpoint has no effect; naming one at a later checkpoint is an error. A wait only holds a step back: every step keeps its declared place, `after=` or not. `steps.extend(name, after=...)` adds names to an existing step's `after=`, so a child changes a parent's step without replacing it. A waited-for step declared later moves up to run just before the first step that waits for it. A loop of written waits is an error. A step has no `before=`.

**A step runs alone unless it says `parallel=True`.** Neighbouring parallel steps run together, up to `--concurrency`; any other step is a barrier. A forgotten flag costs speed, never two tools writing one file. The one lock is the **machine lock** (`machine_lock="brew"`), shared by every bake process of the user, because `bake foreach` runs one process per SubBakebook.

**Tier decides whether a step runs; checkpoint decides when.** Neither sets the other: `managed-content-lock` is a project-tier step that must run at update's `pre`. A command declares its tiers in order and a required default tier (lint: fast, slow, default fast; setup-dev and update: project, tools, platform, default platform). A child adds a tier with `add_tier(name, before=... or after=...)`, so a `medium` lint tier goes after `fast` without restating the parent's tiers, and a tier the parent adds in a later release stays. A run selects every tier up to the default; each `-s` adds one, each `-f` drops one; `--tier` (repeatable) picks tiers exactly; `--all-tiers` (`-a`) picks every tier. `--tier` and `--all-tiers` cannot be mixed with each other or with `-s` or `-f`. A step named by `--include` runs whatever its tier. Checkpoints do not select. A step's tier is a plain string checked against the collection at runtime, so a step on an added tier needs no cast.

**`before=` places tiers and checkpoints, never steps.** Tiers and checkpoints are positions in one ordered list, so "before `fast`" says only where a name goes, and it is the only way to add one ahead of the first. A step's `before=` would be a wait kept on another step, which is what the `extend` rule above avoids. Adding a tier or checkpoint takes exactly one of `before=` or `after=`; both, neither, an unknown neighbour or a repeated name is an error that suggests the closest name.

**Remove, rename and reorder are a rebuild, not operations.** A child that needs them builds a new collection from the parent's steps with its own tiers, checkpoints and default tier (`LintSteps(parent, tiers=..., checkpoints=..., default_tier=...)`). A parent step left on a tier or checkpoint the rebuild dropped fails at placement with its name, so a rebuild never loses a step silently.

**CI runs `bake lint --all-tiers`, and `--help` names no tier.** CI must run every check whatever tiers a bakebook added, and `--slow` reaches only one tier above the default. The help of `--tier`, `-s` and `-f` is written once for every bakebook, so it describes tiers without naming them and points to `--plan`, which shows the bakebook's actual tiers.

**The hooks return `Steps`, a named collection, not a dict or a list.** It reads like a mapping and changes only through `add`, `replace`, `remove` and `extend`, each of which raises on the wrong name and lists the existing ones. `replace` keeps every attribute not passed. Every placement error is raised before any step runs. ADR 0011 chose a list for zerv flow jobs because position is their whole placement; a step's placement is its checkpoint, so what a child needs is a name that fails when wrong, which a dict cannot give (`steps[name] = step` both adds and replaces). The type had to be chosen now: a named return type cannot be added later without breaking every override's annotation.

**A step reports its outcome by what it returns.** It returns `Skip(reason)` or `Warn(message, output=..., hint=...)`; anything else, `None` included, is a pass, and a failure raises. Only a failure sets a non-zero exit code; whether it stops the run is `--fail-fast`. A step that never applies to a kind of repo is left out of the collection, so `--plan` shows only what can run.

## Consequences

- A step renamed or removed upstream stops every hook that names it with an error. Placing by checkpoint names no other step, so the docs prefer it to `after=`.
- `--plan` shows checkpoints, the steps that run together, tiers and written waits, so a child can see where its step landed.
- A stepped command exits 1 when any step failed.

## Considered Options

Prototypes of the first three are on the branch `prototype/tier-priority-steps` (deleted once the work shipped).

- **Priority numbers with named stages (`LintStage.FORMAT + 5`)**, this ADR's first version. Rejected: a child had to know the parent's numbers, anchors sat "five below" their stage by convention, and a plain bakebook's own command needed an `IntEnum` to start.
- **Named edges only, no checkpoints.** Rejected: a step must name another step, and a Space never knows a sibling's steps, so "before any formatter" could not be written.
- **`before=`, or a handle (`steps.step("push").add_after(...)`).** Rejected: reverse edges make a step's waits live on other steps; `extend` keeps them on the step.
- **Insert by list position.** Rejected: a second ordering beside checkpoints, and it breaks when the named neighbour moves.
- **Selecting by checkpoint (`--checkpoint`).** Rejected: it mixes what runs with when.
- **A bare dict, a dict subclass, dict helpers, or a list.** Rejected for the silent add-or-replace above.
- **An explicit `Pass()` or an `on_fail=` policy.** Rejected: `None` already passes, and `Warn` says it where the failure is handled.
- **Replacing the whole tier tuple to add a tier.** Rejected: the child restates the parent's tiers, and a tier the parent adds in a later release silently disappears from the child.
- **`remove`, `rename` and `reorder` operations for tiers and checkpoints.** Rejected: each needs its own rules for the steps on the changed name, and they are rare. A rebuild covers all three, and its placement check names any step it would lose.
- **A reserved `--tier all`.** Rejected: it takes a name a project could want for a tier, and mixes picking tiers exactly with picking every one. `--all-tiers` is its own flag.
- **Keeping `bake lint --slow` in CI.** Rejected: it selects one tier above the default, so a tier a project adds above `slow`, or a default moved to an added tier, leaves checks out of CI without a sign.
- **Tier names in `--help` read from the steps hook.** Rejected: the help comes from the command's signature, written once in bakelib, so naming a bakebook's tiers would mean running its hook on every `--help`, and a broken hook would break help. `--plan` already shows the tiers.
