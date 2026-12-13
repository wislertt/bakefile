# 03: `DeployJob.after` orders deploys within a workflow

Status: resolved

**What to build:** A Library maintainer lists `DeployJob(..., after=("pypi",))` and the job waits for `deploy-pypi` in the same workflow. `after` defaults to empty, so existing `DeployJob(...)` calls are unchanged.

**Blocked by:** 01

- [x] A job with `after` needs `deploy-<registry>` for each Registry it names, beside its other needs
- [x] `after` naming a Registry the workflow does not deploy to earlier fails sync, naming the job and the Registry
- [x] Works for inline and caller (reusable) jobs
- [x] Tests at the rendered-file seam for the needs and the error
- [x] Docs describe `after`

## Comments

- 2026-12-13: implemented for inline jobs; `_job_needs()` in `src/bakelib/spaces/github_actions/_deploy_jobs.py` computes every deploy job's `needs`, `after` included, for any job kind. No caller (reusable) job exists before ticket 02, so the caller-job test for `after` lands once 02 merges; resolve this ticket then.
- 2026-12-13: the caller-job test landed with ticket 02: `test_a_crates_caller_with_after_needs_the_earlier_deploy` in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`; the caller takes its needs from `_job_needs()`.
