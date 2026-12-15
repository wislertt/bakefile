# 05: Generated deploy jobs for npm and local-npm

Status: ready-for-agent

**Blocked by:** 01

**What to build:** A maintainer declares `npm` and `local-npm` deploy jobs like any other Registry, and the generated CI and CD workflows run them.

- [ ] A `local-npm` deploy job downloads the per-target artifacts and runs the deploy in the job.
- [ ] An `npm` deploy job calls the generated reusable npm workflow, which has `id-token: write`, so one npm trusted-publisher entry covers CI and CD.
- [ ] Deploy-job snapshot tests cover both registries in CI and CD.
- [ ] `bake update-expected` regenerates the snapshots; any managed template change follows "Rules for templates".
