# Spec: checkpoints and tiers for stepped commands

Status: ready-for-agent

Follows [the step model spec](spec.md) and replaces its ordering: priority numbers and named stages give way to **checkpoints**. Decision record: [ADR 0013](../../docs/adr/0013-stepped-commands-order-by-checkpoints.md). Prototype: branch `prototype/tier-priority-steps` (commit `5946a9b`, deleted once the work shipped). Research notes: `step-ordering-in-other-tools.md` and `dependency-edge-apis.md` under `.tracker/step-model/research/`. Nothing has been released, so no compatibility is kept.

## Problem Statement

A stepped command orders its steps by a priority number, usually a named stage (`LintStage.FORMAT + 5`). That works for bakelib's three commands and is hard for everyone else:

- A child that adds a step must know the parent's numbers, and anchor steps sit "five below" their stage only by convention.
- A plain bakebook that wants its own stepped command must define an `IntEnum` of stages and pick numbers before it can run one step, and nothing public lets it run a stepped command at all.
- A child that needs a parent's step to wait for its own step has to replace the parent's step and copy its fields.
- Tiers are hard-coded per command (`-s` for lint, `-f` for setup-dev and update), `--tier` takes one tier, and `--include` silently selects nothing when the named step is in an unselected tier.
- `--plan` shows numbers, which say little about what runs together or why a step is where it is.

## Solution

A stepped command declares named **checkpoints** that run in series, and every step names its checkpoint with `at=`. A child places a step by checkpoint alone. Inside a checkpoint, steps run in declared order unless one writes `after=`; `steps.extend(name, after=...)` makes an existing step also wait. **Tier** stays separate: it decides whether a step runs, the checkpoint decides when. A command declares its tiers and a **default tier**; `-s` and `-f` move from the default, `--tier` picks tiers exactly and may repeat. `--plan` shows a tier line and a table grouped by checkpoint, with a bracket joining the steps that run together. Any bakebook can build and run its own stepped command with the same public pieces bakelib uses.

## User Stories

1. As a bakebook author, I want to build my own stepped command from public pieces, so that I get rows, tally, `--plan` and selection flags without copying bakelib internals.
2. As a bakebook author, I want a stepped command without checkpoints to run its steps in declared order, so that a simple command needs no setup.
3. As a bakebook author, I want to declare checkpoints in order, so that groups of steps run in series.
4. As a bakebook author, I want an error when two checkpoints share a name, so that a typo in the declaration is caught.
5. As a bakebook author, I want every step of a command with checkpoints to require `at=`, so that no step lands somewhere by accident.
6. As a bakebook author, I want `at=` on a command without checkpoints to be an error, so that a step never claims a place that does not exist.
7. As a bakebook author, I want an unknown checkpoint name to fail with the list of checkpoints, so that a typo is fixed at once.
8. As a child Space author, I want to add a step at a parent's checkpoint without knowing the parent's steps, so that my step survives the parent's changes.
9. As a child Space author, I want to add a checkpoint of my own after an existing one, so that I can introduce a phase the parent did not have.
10. As a step author, I want steps of one checkpoint to run in declared order by default, so that the common case needs no names.
11. As a step author, I want `after=` to name the steps mine waits for inside its checkpoint, so that I can order steps that depend on each other.
12. As a step author, I want `after=` naming a step at an earlier checkpoint to be allowed and have no effect, so that I can state a dependency that the checkpoints already satisfy.
13. As a step author, I want `after=` naming a step at a later checkpoint to be an error, so that an impossible order is caught.
14. As a step author, I want `after=` naming a missing step to fail with the existing names, so that a typo is caught where I wrote it.
15. As a child Space author, I want `steps.extend(name, after=...)` to make a parent's step also wait for mine, keeping its declared place, so that I do not replace and copy it.
16. As a child Space author, I want a written wait to move the waited-for step up to just before the waiting one, so that my `extend` works even when declared order says otherwise.
17. As a bakebook author, I want waits that form a loop to fail with the loop spelled out, so that I can see which wait to remove.
18. As a bakebook author, I want a removed step that another step still waits for to be an error naming both, so that a removal never silently drops an order.
19. As a bakebook author, I want every placement error raised before any step runs, so that a broken plan never half-runs.
20. As a step author, I want neighbouring parallel steps to run together and every other step alone, so that a forgotten flag costs speed, never a race.
21. As a bakebook author, I want to declare a command's tiers in order with a required default tier, so that a plain run does what I intend.
22. As a bakebook author, I want a step's tier checked against the command's tiers, so that a misspelt tier fails.
23. As a user, I want each `-s` to add one tier above the default and each `-f` to drop one, within the declared tiers, so that one pair of flags works for every stepped command.
24. As a user, I want `--tier` to repeat and pick exactly the named tiers, so that I can run, say, medium and slow without fast.
25. As a user, I want `--tier` with `-s` or `-f` to be an error, so that I am not left guessing which wins.
26. As a user, I want an unknown `--tier` to fail with the list of tiers, and to see the tier names in `--help`, so that I know what to type.
27. As a user, I want a step named by `--include` to run whatever its tier, so that naming a step always runs it.
28. As a user, I want `--exclude` to drop steps by name, so that I can skip one step without changing tiers.
29. As a user, I want `--plan` to start with a tier line marking the selected tiers, so that I see what this run covers.
30. As a user, I want `--plan` to show each checkpoint once, a bracket joining the steps that run together, each step's tier, what it wrote it waits for, its machine lock and whether it is selected, so that I can see where a step landed and why.
31. As a user, I want unselected rows dimmed from the step name on, and a waited-for step that will not run dimmed, so that the plan reads at a glance.
32. As a user, I want the tally to count steps left out by tier as "not run", so that I know a run skipped part of the work.
33. As a user, I want a misspelt name in `at=`, a tier or `--tier` to suggest the closest name, so that typos are quick to fix.
34. As a lint user, I want lint's checkpoints to be pre-format, format and check, with tiers fast and slow and default fast, so that `bake lint` and `bake lint -s` behave as today.
35. As a setup-dev and update user, I want their checkpoints to be pre, platform, tools, project and post, with tiers project, tools and platform and default platform, so that `-f` and `-ff` behave as today.
36. As an update user, I want the steps at `post` to run in the second bake process, so that they run on the upgraded code as today.
37. As a Space author, I want every bakelib Space's steps placed by checkpoint, so that the built-in Spaces show the pattern to copy.
38. As a reader of the docs, I want the stepped commands page and the release notes to describe checkpoints, tiers and `extend`, so that I learn the model in use.
39. As a bakefile developer, I want `bake console-demo` to run a stepped command with the real selection flags and `--plan`, plus fixed scenes in `demo all`, so that I can see every stepped output by eye and try the flags by hand.

## Implementation Decisions

**Steps and the collection**

- `Step` loses `priority` and gains `at` (a checkpoint name, or none) and `after` (one name or several). Its tier is a string checked against the command's tiers; a command without tiers takes steps with no tier.
- The typed step classes (`LintStep`, `SetupDevStep`, `UpdateStep`) stay, with their default tiers. The stage enums, the tier-to-stage default, `resolved_priority` and `add(after=/before=)` positioning are removed.
- `Steps` takes optional `checkpoints`, optional `tiers` and a `default_tier` that is required when tiers are given and must be one of them. Duplicate checkpoint or tier names are errors.
- The verbs are `add`, `replace`, `remove` and `extend(name, after=...)`. `extend` checks every name when called and adds the waits to the step's own `after`; the step keeps its declared place, since a wait never moves the waiting step. `replace(name, after=...)` sets every wait, including those `extend` added.
- A child adds a checkpoint with `add_checkpoint(name, after=existing)`; an unknown or repeated name is an error.
- Bakelib builds each command's base collection with its checkpoints and tiers: lint (pre-format, format, check; fast, slow; default fast), setup-dev and update (pre, platform, tools, project, post; project, tools, platform; default platform). Tier order becomes cheapest first, so setup-dev's and update's tier tuple is reversed from today's widest-first.

**Ordering** (from the prototype)

For each checkpoint in order:

1. Written waits are `after`, which holds the waits added by `extend`. A wait on an earlier checkpoint is dropped, one on a later checkpoint is an error, one on a missing step is an error.
2. Every step, with `after` or not, takes its place in a sequence in declared order; placing a step first places, recursively, the steps it waits for (a written wait beats declared order).
3. In that sequence, a run of neighbouring parallel steps is a group, and the step after a group waits for all of it.
4. A topological sort gives rounds; within a round, parallel steps come first, then sequence position. A cycle among written waits is an error listing the loop, without the list of existing steps.

The runner runs the planned order; the steps that share a round and are parallel form one batch, as batches work today.

**Selection**

- Selected tiers: with `--tier`, exactly those named, in declared order; otherwise every tier up to the default, moved one up per `-s` and one down per `-f`, clamped to the declared tiers. `--tier` with `-s` or `-f` is an error; `--tier` on a command without tiers is an error; `-s` and `-f` on a command without tiers do nothing.
- With `--include`, the tier filter does not apply. `--exclude` applies after.
- Every error message that names a step, checkpoint or tier suggests the closest match.

**Running and output**

- A public run function takes the context, the command name, the hook that returns the steps and the usual options (`fast`, `slow`, `tier`, `include`, `exclude`, `plan`, `fail_fast`, `concurrency`), and is exported from `bakelib` with the matching option types in `bakelib.params`. Lint, setup-dev and update use it.
- `--plan` prints a tier line (`TIERS  ● fast  ● medium  ○ slow`, with `*`/`-` without Unicode; with `--include`, a dim line saying include picks the steps), then the table. Columns: CHECKPOINT when the command has checkpoints, STEP with a `┌ │ └` bracket (`/ | \` in ASCII) joining a batch, TIER when the command has tiers, WAITS FOR (written waits only), LOCK when any step has one, SELECTED. The checkpoint name appears once per section. Styles: header dim, checkpoint and bracket blue, step name bold, `-` dim; an unselected row is dim from the step name on; a waited-for step that is not selected is dim.
- The planned wait list lives on the planned step, not on `Step`.
- The tally adds "N not run" for steps left out by tier (`✓ ship  7 passed, 4 not run in 2.2s`). Steps left out by `--include` or `--exclude` are not counted.
- `--help` lists the tier names for `--tier`.
- In update, the steps at `post` run in `post-update`, replacing the priority boundary.

**Console demo**

- `ConsoleDemoBakebook` in `bakefile.py` gains a `stepped` command in the `console-demo` group, built only from the public run function and `Steps`, so it doubles as the example to copy. It exposes the real `-s`, `-f`, `--tier`, `--include`, `--exclude` and `--plan` options (so `bake console-demo stepped -s --plan` works by hand).
- Its steps are shell commands of a few seconds, no real tools. They cover: checkpoints in series, a parallel batch with shared live rows, an alone step, a written `after=`, a step with a machine lock, and three tiers (fast, medium, slow; default medium) so that the default run leaves steps out.
- Fixed scenes call the same command with preset options: `stepped` (passes), `stepped-fail` (one batch step fails), `stepped-plan` (`--plan` with the tier line, brackets, waits, lock and dimmed rows), `stepped-not-run` (the "not run" tally), `stepped-flat` (no checkpoints or tiers, declared order) and `stepped-error-fail` (a misspelt `at=` raises its error, with a suggestion, before any step runs). Every scene runs in `demo all` under the `-fail` suffix convention.

**Docs**

ADR 0013 and the glossary are already updated. The stepped commands page, the Spaces page tables, the release notes and the site index change from priority and stages to checkpoints, tiers and `extend`.

## Testing Decisions

- A good test drives the public surface a bakebook author or user touches and asserts what they see: the run order, the `--plan` text, the commands that ran, the tally and the exit code. No test reads private fields or the round numbers.
- **Seam 1, the `Steps` collection** (prior art: the collection tests). Build a collection with checkpoints and tiers, change it with the four verbs and `add_checkpoint`, and assert the planned order and each error. Edge cases to cover, at least: no checkpoints; one checkpoint; empty checkpoint; `at=` missing, unknown, or given without checkpoints; duplicate checkpoint or tier names; default tier missing or unknown; step tier unknown or given without tiers; `after=` within a checkpoint, to an earlier one (no effect), to a later one (error), to a missing step; `after=` naming a step of the same `add` call; `extend` keeping the declared place, with a misspelt name, twice on one step; a written wait pulling a step forward across declared order; parallel neighbours grouping, broken by an alone step, and a group followed by a waiting step; loops of two and three steps; removing a step that another waits for; `replace` changing `at=` or tier; a child checkpoint added after the first, middle and last; the closest-name suggestion.
- **Seam 2, a stepped command run end to end** (prior art: the lint, setup-dev and update stepped tests, and the CLI tests that use `CliRunner`). A test bakebook declares its own stepped command through the public run function. Cover: `--plan` text for checkpoints, brackets, tier line, written waits, dimmed rows; default tier, `-s`, `-ss` past the top, `-f`, `-ff` past the bottom, `-s -f`; repeatable `--tier`, duplicate `--tier`, `--tier` with `-s`, unknown `--tier`, `--tier` without tiers; `--include` across tiers, `--exclude` of a waited-for step; the "not run" count in the tally, and its absence with `--include` or when everything ran; a command without checkpoints or tiers; an error raised before any step runs.
- Lint, setup-dev and update keep their existing command tests, rewritten from priorities to checkpoints, so `bake lint`, `bake lint -s`, `bake setup-dev -f` and `bake update -ff` select and order the same steps as today. The `post` boundary is tested with the existing two-process update tests.
- Tests that only test priority and stages are deleted with that code.
- The console demo is checked by running `bake console-demo all` (every scene passes or fails as meant) and by eye; it gets no unit tests of its own.
- Tests follow `tests/README.md` and `CODING_STANDARDS.md`; the autouse guard against real platform and tools steps stays as it is.

## Out of Scope

- Selecting steps by checkpoint (`--checkpoint`).
- `before=` on a step, a step handle, or inserting by list position.
- A child checkpoint placed before the first checkpoint.
- Typed checkpoint or tier names (an enum or `Literal` per command); names stay strings, with closest-name suggestions.
- Changes to the machine lock, interactive steps, step outcomes, `foreach` or the release candidate workflow.
- The prototype's `lint2`, `ship` and pipeline bakebooks, which stay on the prototype branch. The console demo scenes are written fresh, not ported from them.

## Further Notes

- This must land before ticket 22 (first release candidate), which is blocked by this spec's tickets.
- The prototype's `--plan` and tier line output, and the error messages, are the reference for wording.
