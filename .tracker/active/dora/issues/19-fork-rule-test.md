# 19: A test for the fork rule

Status: resolved

**Blocked by:** None (can start immediately).

## What to build

"The fork rule" of [`recording-redesign.md`](../recording-redesign.md) (decision 8; bakefile principle "A fork's pull request writes nothing"). A test walks every workflow the zerv flow renders (the `.expected` snapshots of `test_zerv_flow.py` and bakefile's own `.github/workflows/`) and fails, naming the workflow and job, when a job that runs `bake deploy` or holds a `write` permission has no own-repo gate in its `if:`. `OWN_REPO` today sits in `src/bakelib/spaces/python/space.py` and is false on `workflow_dispatch` and `schedule`; move it where every flow reads it and make the job gate pass every event that is not a pull request, so cd's manual runs and the scheduled report still run. Add the gate to every generated job that lacks it.

## Acceptance criteria

- [x] The test fails on a snapshot with a deploying or writing job and no gate, naming the job, and passes on every shipped snapshot.
- [x] Every generated deploy job, `tag-pre-release`, cd's versioning jobs with `contents: write`, and `deploy-report` carry the gate.
- [x] A `push`, `workflow_dispatch` or `schedule` run passes the gate; a `pull_request` from a fork does not; a same-repo `pull_request` does.
- [x] Coverage and Sonar steps still use the same expression.

## Tests

- Unit, in `tests/unit/bakelib/spaces/github_actions/`: the walk over snapshots, plus a hand-made workflow without the gate.

## Comments

- 2026-12-21, implement: `OWN_REPO` now lives in `src/bakelib/spaces/base/steps.py` as `(!github.event.pull_request || github.event.pull_request.head.repo.full_name == github.repository)`, fed to templates as the bakefile value `own_repo`. The test (`tests/unit/bakelib/spaces/github_actions/test_fork_rule.py`) does not count `id-token: write` as a write, so the `test` job keeps running for a fork; a job calling a local workflow that runs `bake deploy` counts as deploying; `record-deploy-events` passes on its `workflow_run` head-repository check until ticket 16 removes it. Dry-run deploy jobs carry the gate too. Coverage and Sonar now upload on a manual run.
