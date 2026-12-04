# 29: Remove priority and stages

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** The old ordering is gone: no step has a priority, and the stage enums, the tier-to-stage default, `add(after=/before=)` positioning and the old run path are deleted with their exports and tests.

**Blocked by:** 26, 27, 28

**Status:** resolved

- [x] `Step` has no `priority`; `LintStage`, `SetupDevStage` and `UpdateStage` are no longer exported or defined.
- [x] `add` has no positioning arguments.
- [x] Tests that only covered priority and stages are deleted; `bake lint` and `bake test` pass.
