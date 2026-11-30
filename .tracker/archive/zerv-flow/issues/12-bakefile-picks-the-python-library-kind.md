# 12: bakefile's bakebook picks the Python library kind

Status: resolved

Blocked by: 11

Spec: [zerv flow jobs and sections](../spec.md), story 70, and "Upgrade and bakefile's own repo" under Implementation Decisions.

**What to build:** bakefile's own repo dogfoods the shipped kind. Its bakebook sets `zerv_flow` to the Python library kind and its hook only shows ci's Deployment without environment section, which holds its hand-written `publish-test-pypi` job. The job strings, the list of reusable workflow files and the flow value written out in the bakebook are gone.

- [x] The bakebook picks the Python library kind with the class attribute and shows ci's Deployment without environment section in `_get_zerv_flow_jobs()` through `super()`
- [x] The three job strings, the hand-written flow value, the reusable workflow list and the imports only they used are removed from the bakebook
- [x] `bake mc sync` rewrites ci and cd with one difference only: the reworded secrets comment of `test` and of `publish-pypi`. Jobs, order, pins and blocks are the same, and `publish-test-pypi` stays in the `deploy` blocks of ci and cd as the repo wrote it
- [x] `bake.lock` keeps its editable blocks; only hashes change
- [x] `bake --dry-run update` still reports the same pin sources
- [x] The backlog note on zerv flow stack jobs is deleted, and nothing links to it any more (the spec and the plan say the spec took it)
- [x] The repo is green: a second `bake mc sync` writes nothing, `bake lint` passes, the targeted tests pass

## Comments

- `bakefile.py` sets `zerv_flow = ZERV_FLOW_PYTHON_LIB` and its `_get_zerv_flow_jobs()` appends `ZERV_CHECK_DEPLOY_LABEL` to ci's `deploy` section through `super()`. Its imports from `bakelib.spaces.github_actions` are down to those two names and `ZervFlowJobs`.
- Sync result against the files before the change: `ci.yml` differs in one line and `cd.yml` in two, each the reworded secrets comment (`test` in both, `publish-pypi` in cd). In `bake.lock` only the two `hash` lines of ci and cd changed; the editable blocks, with `publish-test-pypi`, are as they were. `bake --dry-run update` printed the same 24 lines before and after, with the one pin source line `Would bump action pins in src (dry run)`.
- Changed after review: the `deploy` label gate is gone from ci. The hook now sets `jobs.ci.deploy.shown = True` and declares no job, and `publish-test-pypi` runs on the `pre-release` label through `check-pre-release`. The import of `ZERV_CHECK_DEPLOY_LABEL` is removed, and the first comment and the sync result below describe the state before this.
- The backlog note is deleted. Three markdown links pointed at it (the spec's intro, the plan's "Still open" item and ticket 11's Spec line); each is now plain text that says the note was deleted in ticket 12.
