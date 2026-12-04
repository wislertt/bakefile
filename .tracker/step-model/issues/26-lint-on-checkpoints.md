# 26: Lint on checkpoints

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps` (deleted once the work shipped).

**What to build:** `bake lint` runs through the new path with checkpoints pre-format, format and check, and tiers fast and slow with default fast. Every bakelib Space places its lint steps by checkpoint, so `bake lint` and `bake lint -s` select and order the same steps as before.

**Blocked by:** 25

**Status:** resolved

- [x] Every Space's lint steps use `at=` (and `after=` where order inside a checkpoint matters), no priority.
- [x] `bake lint --plan` and `bake lint -s --plan` in this repo list the same steps in the same order and batches as before.
- [x] The existing lint command tests pass, rewritten from priorities and stages to checkpoints.
