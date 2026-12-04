# 05: zerv flow pre-commit workflow becomes lint

**What to build:** The shared `pre-commit` CI workflow becomes `lint`: it always runs `bake lint --slow`, and runs the hook tool's checks with the command the hook tool gives only when one is listed, so zerv flow never hard-codes pre-commit (spec: CI; user stories 45 to 48, 50).

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] The workflow is `lint` everywhere: its file, job and check name, the CI workflow value stack Spaces target, the default workflows of a CI step, and zerv flow's check job
- [ ] With a hook tool, the workflow has the hook-run step and its cache, running the hook tool's CI command; without one, neither appears
- [ ] Both renders pass `jactionlint` and match their expected files
- [ ] Sync removes the old `pre-commit` workflow file as a managed file bake stopped producing (confirmed, or handled)
- [ ] Existing CI steps that targeted `pre-commit` (Python's) target `lint`
- [ ] This repo's workflows re-synced; `bake mc sync` reports up to date
