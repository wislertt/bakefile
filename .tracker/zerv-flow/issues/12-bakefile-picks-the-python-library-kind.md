# 12: bakefile's bakebook picks the Python library kind

Status: ready-for-agent

Blocked by: 11

Spec: [zerv flow jobs and sections](../spec.md), story 70, and "Upgrade and bakefile's own repo" under Implementation Decisions.

**What to build:** bakefile's own repo dogfoods the shipped kind. Its bakebook sets `zerv_flow` to the Python library kind and its hook adds only the `deploy` label gate to ci, which its hand-written `publish-test-pypi` job needs. The job strings, the list of reusable workflow files and the flow value written out in the bakebook are gone.

- [ ] The bakebook picks the Python library kind with the class attribute and adds the ci gate in `_get_zerv_flow_jobs()` through `super()`
- [ ] The three job strings, the hand-written flow value, the reusable workflow list and the imports only they used are removed from the bakebook
- [ ] `bake mc sync` rewrites ci and cd with one difference only: the reworded secrets comment of `test` and of `publish-pypi`. Jobs, order, pins and blocks are the same, and `publish-test-pypi` stays in the `deploy` blocks of ci and cd as the repo wrote it
- [ ] `bake.lock` keeps its editable blocks; only hashes change
- [ ] `bake --dry-run update` still reports the same pin sources
- [ ] The backlog note on zerv flow stack jobs is deleted, and nothing links to it any more (the spec and the plan say the spec took it)
- [ ] The repo is green: a second `bake mc sync` writes nothing, `bake lint` passes, the targeted tests pass

## Comments
