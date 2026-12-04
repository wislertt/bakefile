# 23: A bakebook's own stepped command, ordered by checkpoints

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** A plain bakebook declares its own stepped command: it builds a `Steps` collection with checkpoints, places each step with `at=`, orders steps inside a checkpoint with `after=`, lets a child make an existing step also wait with `extend`, adds a checkpoint of its own with `add_checkpoint(name, after=...)`, and runs it through a new public run function exported from `bakelib`. This is the expand step: lint, setup-dev and update keep their priority path untouched until 26 to 28.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `Steps` takes optional checkpoints; duplicate checkpoint names are an error.
- [x] With checkpoints, a step without `at=` or with an unknown checkpoint is an error listing the checkpoints; without checkpoints, `at=` is an error and steps run in declared order.
- [x] `after=` inside a checkpoint orders steps; naming an earlier checkpoint's step has no effect; naming a later checkpoint's step, or a missing step, is an error. A step may name another step of the same `add` call.
- [x] `extend(name, after=...)` checks every name when called, keeps the step's declared place, and can be called more than once; the record of added waits is not a public field.
- [x] A written wait beats declared order: the waited-for step runs just before the waiting one.
- [x] Neighbouring parallel steps run together; an alone step breaks a group; the step after a group waits for all of it.
- [x] A loop of written waits is an error spelling out the loop, without the list of existing steps. Removing a step that another waits for is an error naming both.
- [x] `add_checkpoint(name, after=existing)` inserts after the first, a middle or the last checkpoint; an unknown or repeated name is an error.
- [x] `replace` changing `at=` is checked again.
- [x] Every placement error is raised before any step runs, and messages suggest the closest name.
- [x] The public run function takes the context, command name, steps hook and the usual options (`include`, `exclude`, `plan`, `fail_fast`, `concurrency`), with option types in `bakelib.params`; `--plan` shows the planned order.
- [x] Tests at seam 1 (the collection) cover the edge cases listed in the spec; at least one seam 2 test runs a test bakebook's own command end to end.
