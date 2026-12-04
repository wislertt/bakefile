# 24: Plan table grouped by checkpoint

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** `--plan` on a stepped command run through the new path shows where each step landed and why: the checkpoint once per section, a bracket joining the steps that run together, and what each step wrote it waits for.

**Blocked by:** 23

**Status:** resolved

- [x] Columns: CHECKPOINT (only when the command has checkpoints), STEP with a `┌ │ └` bracket for a batch (`/ | \` without Unicode), WAITS FOR, LOCK (only when a step has one), SELECTED.
- [x] The checkpoint name appears once, where its steps begin.
- [x] WAITS FOR shows written waits only (`after=` and `extend`), not those that come from declared order.
- [x] Styles: header dim, checkpoint and bracket blue, step name bold, `-` dim; an unselected row is dim from the step name on; a waited-for step that is not selected is dim.
- [x] The planned wait list lives on the planned step, not on `Step`.
- [x] Seam 2 tests assert the plan text for checkpoints, a batch, a single step, written waits and an unselected row.
