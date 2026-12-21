# 16: Deploy and check-deploy push their own event

Status: ready-for-agent

**Blocked by:** 15, 19.

## What to build

"Recording" of [`recording-redesign.md`](../recording-redesign.md) (decisions 4, 5, 7, 9, 10 and 11). The record steps of `deploy` and `check-deploy` push the event to the storage branch through the storage helper, locally and in any CI, with `source` (`github-actions`, `ci`, `local`) detected from the environment, `dirty` (the base commit is the event's `sha`, decision 17), and, where no CI context gives them, `repo` from `origin`'s URL as owner/name, `ref` the current branch's ref, `from_pull_request` false and a generated UUID `run_id` (decision 22; the `run_id` check accepts a UUID). The schema stays 1. A failed local push leaves the event in `.git/bake/deploy-events/` under the clone's common git dir, and the next record step in that clone pushes it; in CI it warns and the event is lost. The deploy's exit code never changes. Add `deploy_failure_reaches_users` (default `False`) on `UnitDeployEventsSpace`. Remove `bake record-deploy-events`, `record-deploy-events.yml`, the `deploy-event-*` upload step and the `deploy-events/` workspace folder; give each generated recording deploy job `contents: write`. Make `security.yml`'s `push` trigger ignore the storage branch (decision 21). Amend ADR 0028 (decision 26) and the glossary's "Deploy event" (no longer "in CI" only).

## Acceptance criteria

- [ ] With no CI env, `bake deploy` against a local bare remote pushes one `deployed` event with `source: local`; `bake check-deploy` pushes its check event the same way.
- [ ] With `GITHUB_ACTIONS=true` and the run's `GITHUB_*` set, the event has `source: github-actions` and today's run fields; with `CI` set alone, `source: ci`.
- [ ] A local event holds `repo` as `origin`'s owner/name, the current branch's `ref`, `from_pull_request: false`, a UUID `run_id` and `schema: 1`, and reads back.
- [ ] A deploy from a tree with uncommitted tracked changes records `dirty: true` with its base commit as `sha`, and no `range_start`, `fixes` or `changes`.
- [ ] A refused push locally leaves the event in `.git/bake/deploy-events/`, untracked; the next `deploy` or `check-deploy` in the clone (any worktree) pushes it with its own and removes it. In CI a refused push warns and keeps nothing. The command's exit code is the same as with no recording.
- [ ] With `deploy_failure_reaches_users = True`, a failed `deploy` phase records `deployed` then `check-failed` for its version and the command fails; with `False`, it records nothing.
- [ ] `bake -n` records and pushes nothing.
- [ ] `record-deploy-events` is gone from the CLI, the managed workflows and `bake.lock`; no generated job uploads a `deploy-event-*` artifact; each recording deploy job holds `contents: write`, and the fork rule test (ticket 19) passes.
- [ ] Events written before this ticket still read.
- [ ] `security.yml` (template and bakefile's own) ignores pushes to `bake_data_branch`.
- [ ] ADR 0028, `docs/reference/GLOSSARY.md` ("Deploy event") and `docs/site/bakelib/spaces.mdx` say how events are recorded now.

## Tests

- Integration, against a local bare remote: local, GitHub Actions and plain-CI pushes; a `pre-receive` hook refusing the push, then a second run landing both events; a dirty tree.
- Unit, `test_capture.py`: `source` detection, `deploy_failure_reaches_users`, the pending folder under a worktree.
- Unit, `test_zerv_flow.py` snapshots: no upload step, `contents: write` on recording deploy jobs, no record workflow.

## Comments
