# 30: Docs for checkpoints and tiers

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** A reader of the docs site learns the model in use: checkpoints, `at=`, `after=`, `extend`, `add_checkpoint`, declared tiers and the default tier, the selection flags, the plan table, and how a bakebook builds its own stepped command.

**Blocked by:** 29

**Status:** resolved

- [x] The stepped commands page describes checkpoints and tiers in place of priority and stages, with an example of a bakebook's own stepped command and of a child using `extend`.
- [x] The Spaces page tables list each step's checkpoint and tier.
- [x] The step model release notes and the site index say checkpoints, not stages.
