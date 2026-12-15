# 06: Docs and zerv check

Status: ready-for-agent

**Blocked by:** 02, 03, 04, 05

**What to build:** A maintainer finds `NodeLibSpace` in the site docs next to the other Library Spaces, and zerv's npm mixin is shown to work on bakelib's `NodeLibSpace` with only an import swap and the new seam.

- [ ] Site docs cover the three hooks, the `npm` and `local-npm` registries, the Rehearsal, npm trusted-publisher setup (one entry, the reusable workflow) and the dist-tag rule, using the glossary terms Rehearsal and Publish phase.
- [ ] Zerv's npm mixin and its tests run against this branch through a local path override, importing `NodeLibSpace` from bakelib and adding its self-test steps through the seam; zerv's repo is not changed.
- [ ] Any gap found is fixed here or recorded in the spec.
- [ ] `bake lint --all-tiers` and `bake test` pass.
