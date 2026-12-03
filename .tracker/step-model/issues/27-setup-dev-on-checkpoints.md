# 27: Setup-dev on checkpoints

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps`.

**What to build:** `bake setup-dev` runs through the new path with checkpoints pre, platform, tools, project and post, and tiers project, tools and platform (cheapest first) with default platform. Every bakelib Space places its setup-dev steps by checkpoint, so `bake setup-dev`, `-f` and `-ff` select and order the same steps as before.

**Blocked by:** 25

**Status:** ready-for-agent

- [ ] Every Space's setup-dev steps use `at=`, no priority; steps that took their tier's stage by default now name that checkpoint.
- [ ] `bake setup-dev --plan`, `-f --plan` and `-ff --plan` list the same steps in the same order as before (plan only: never a real platform or tools run).
- [ ] The existing setup-dev command tests pass, rewritten to checkpoints.
