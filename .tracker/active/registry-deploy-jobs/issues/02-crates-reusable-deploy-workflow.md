# 02: crates deploys from a generated reusable workflow

Status: ready-for-agent

**What to build:** A Rust Library lists `DeployJob("cd", "crates")` and gets a working crates deploy with no hand-written job. RustLibSpace brings crates (trusted publishing, no `dist/`, crates.io auth step and token, reusable). bakelib writes `deploy-<registry>.yml` as a managed file, with `version` and `dry_run` inputs, and the workflow that deploys gets a caller job. One step builder serves the inline jobs and the reusable workflow. See the spec's Implementation Decisions.

**Blocked by:** 01

- [ ] `UNGENERATED_REGISTRIES` is gone; `DeployJob("cd", "crates")` renders a caller job and `deploy-crates.yml`
- [ ] `deploy-crates.yml` runs the crates.io auth step (skipped on a dry run), passes its token as `BAKE_PUBLISH_TOKEN`, passes the semver version from zerv-versioning, and downloads no `dist/`
- [ ] `deploy-crates.yml` is in `bake.lock` with editable runner, timeout and extra-steps blocks, and the "the caller grants the permissions" header
- [ ] A workflow whose deploy jobs all skip `dist/` gets no `build` job
- [ ] The inline jobs and the reusable workflow share one step builder
- [ ] Each distinct step list gets its own anchor, editable block and pin blocks; a pypi plus test-pypi project keeps the `deploy-steps` anchor and `deploy_steps` block names
- [ ] `allow_fail` on a reusable deploy fails sync
- [ ] Tests at the rendered-file seam: crates alone, pypi plus crates in one workflow, and the `allow_fail` error
- [ ] Docs and upgrade notes cover the crates deploy and its trusted-publisher registration
