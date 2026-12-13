# 03: `DeployJob.after` orders deploys within a workflow

Status: ready-for-agent

**What to build:** A Library maintainer lists `DeployJob(..., after=("pypi",))` and the job waits for `deploy-pypi` in the same workflow. `after` defaults to empty, so existing `DeployJob(...)` calls are unchanged.

**Blocked by:** 01

- [ ] A job with `after` needs `deploy-<registry>` for each Registry it names, beside its other needs
- [ ] `after` naming a Registry the workflow does not deploy to earlier fails sync, naming the job and the Registry
- [ ] Works for inline and caller (reusable) jobs
- [ ] Tests at the rendered-file seam for the needs and the error
- [ ] Docs describe `after`
