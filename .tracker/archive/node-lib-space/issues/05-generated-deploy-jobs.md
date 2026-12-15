# 05: Generated deploy jobs for npm and local-npm

Status: resolved

**Blocked by:** 01

**What to build:** A maintainer declares `npm` and `local-npm` deploy jobs like any other Registry, and the generated CI and CD workflows run them.

- [x] A `local-npm` deploy job downloads the per-target artifacts and runs the deploy in the job.
- [x] An `npm` deploy job calls the generated reusable npm workflow, with `id-token: write`, so CI and CD share one upload job (one trusted-publisher entry per calling workflow).
- [x] Deploy-job snapshot tests cover both registries in CI and CD.
- [x] `bake update-expected` regenerates the snapshots; any managed template change follows "Rules for templates".
