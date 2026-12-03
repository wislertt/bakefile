# 28: Update on checkpoints, post as the process boundary

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps`.

**What to build:** `bake update` runs through the new path with the same checkpoints and tiers as setup-dev. The steps at `post` run in `post-update`, the second bake process, on the upgraded code, replacing the priority boundary.

**Blocked by:** 25

**Status:** ready-for-agent

- [ ] Every Space's update steps use `at=`, no priority.
- [ ] Steps at `post` run in `post-update`, and the run still ends with one summary across both processes.
- [ ] `bake update --plan`, `-f --plan` and `-ff --plan` list the same steps in the same order as before (plan only).
- [ ] The existing update and two-process tests pass, rewritten to checkpoints.
