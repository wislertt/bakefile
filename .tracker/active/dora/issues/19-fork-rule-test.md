# 19: A test for the fork rule

Status: ready-for-agent

**Blocked by:** None (can start immediately).

## What to build

"The fork rule" of [`recording-redesign.md`](../recording-redesign.md) (decision 8; bakefile principle "A fork's pull request writes nothing"). A test walks every workflow the zerv flow renders (the `.expected` snapshots of `test_zerv_flow.py` and bakefile's own `.github/workflows/`) and fails, naming the workflow and job, when a job that runs `bake deploy` or holds a `write` permission has no own-repo gate in its `if:`. `OWN_REPO` today sits in `src/bakelib/spaces/python/space.py` and is false on `workflow_dispatch` and `schedule`; move it where every flow reads it and make the job gate pass every event that is not a pull request, so cd's manual runs and the scheduled report still run. Add the gate to every generated job that lacks it.

## Acceptance criteria

- [ ] The test fails on a snapshot with a deploying or writing job and no gate, naming the job, and passes on every shipped snapshot.
- [ ] Every generated deploy job, `tag-pre-release`, cd's versioning jobs with `contents: write`, and `deploy-report` carry the gate.
- [ ] A `push`, `workflow_dispatch` or `schedule` run passes the gate; a `pull_request` from a fork does not; a same-repo `pull_request` does.
- [ ] Coverage and Sonar steps still use the same expression.

## Tests

- Unit, in `tests/unit/bakelib/spaces/github_actions/`: the walk over snapshots, plus a hand-made workflow without the gate.

## Comments
