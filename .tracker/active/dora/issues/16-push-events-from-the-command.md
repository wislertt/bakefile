# 16: Deploy and check-deploy push their own event

Status: resolved

**Blocked by:** 15, 19.

## What to build

"Recording" of [`recording-redesign.md`](../recording-redesign.md) (decisions 4, 5, 7, 9, 10 and 11). The record steps of `deploy` and `check-deploy` push the event to the storage branch through the storage helper, locally and in any CI, with `source` (`github-actions`, `ci`, `local`) detected from the environment, `dirty` (the base commit is the event's `sha`, decision 17), and, where no CI context gives them, `repo` from `origin`'s URL as owner/name, `ref` the current branch's ref, `from_pull_request` false and a generated UUID `run_id` (decision 22; the `run_id` check accepts a UUID). The schema stays 1. A failed local push leaves the event in `.git/bake/deploy-events/` under the clone's common git dir, and the next record step in that clone pushes it; in CI it warns and the event is lost. The deploy's exit code never changes. Add `deploy_failure_reaches_users` (default `False`) on `UnitDeployEventsSpace`. Remove `bake record-deploy-events`, `record-deploy-events.yml`, the `deploy-event-*` upload step and the `deploy-events/` workspace folder; give each generated recording deploy job `contents: write`. Make `security.yml`'s `push` trigger ignore the storage branch (decision 21). Amend ADR 0028 (decision 26) and the glossary's "Deploy event" (no longer "in CI" only). `GitHubSettingsSpace` declares the rulesets of decision 27 when the bakebook records deploy events, through a new `_get_github_rulesets()` hook.

## Acceptance criteria

- [x] With no CI env, `bake deploy` against a local bare remote pushes one `deployed` event with `source: local`; `bake check-deploy` pushes its check event the same way.
- [x] With `GITHUB_ACTIONS=true` and the run's `GITHUB_*` set, the event has `source: github-actions` and today's run fields; with `CI` set alone, `source: ci`.
- [x] A local event holds `repo` as `origin`'s owner/name, the current branch's `ref`, `from_pull_request: false`, a UUID `run_id` and `schema: 1`, and reads back.
- [x] A deploy from a tree with uncommitted tracked changes records `dirty: true` with its base commit as `sha`, and no `range_start`, `fixes` or `changes`.
- [x] A refused push locally leaves the event in `.git/bake/deploy-events/`, untracked; the next `deploy` or `check-deploy` in the clone (any worktree) pushes it with its own and removes it. In CI a refused push warns and keeps nothing. The command's exit code is the same as with no recording.
- [x] With `deploy_failure_reaches_users = True`, a failed `deploy` phase records `deployed` then `check-failed` for its version and the command fails; with `False`, it records nothing.
- [x] `bake -n` records and pushes nothing.
- [x] `record-deploy-events` is gone from the CLI, the managed workflows and `bake.lock`; no generated job uploads a `deploy-event-*` artifact; each recording deploy job holds `contents: write`, and the fork rule test (ticket 19) passes.
- [x] Events written before this ticket still read.
- [x] ~~`security.yml` (template and bakefile's own) ignores pushes to `bake_data_branch`.~~ Dropped on 2026-12-21: the orphan storage branch holds no workflow, so its pushes start none.
- [x] A bakebook listing `GitHubSettingsSpace` (or `SquashMergeGitHubSettingsSpace`) and `RootDeployEventsSpace` writes a `rulesets:` section in `.github/settings.yml` protecting the default branch and the `v*.*.*` and `*@v*.*.*` tags, pre-release tags (`v*.*.*-*`, `*@v*.*.*-*`) excluded; one without `RootDeployEventsSpace` writes none, and a `rulesets` key in the `repo` block beside declared rulesets fails the sync.
- [x] ADR 0028, `docs/reference/GLOSSARY.md` ("Deploy event") and `docs/site/bakelib/spaces.mdx` say how events are recorded now.

## Tests

- Integration, against a local bare remote: local, GitHub Actions and plain-CI pushes; a `pre-receive` hook refusing the push, then a second run landing both events; a dirty tree.
- Unit, `test_capture.py`: `source` detection, `deploy_failure_reaches_users`, the pending folder under a worktree.
- Unit, `test_zerv_flow.py` snapshots: no upload step, `contents: write` on recording deploy jobs, no record workflow.

## Comments

- 2026-12-21, implement: built on `wislertt/dora-t16-push`. Departures and details are in the spec's Further Notes ("Ticket 16 as built"). What a hostile environment could do, and how the code handles it:
    - Env vars: the storage helper scrubs `GIT_*` (and ignores `GIT_SSH_COMMAND` and `GIT_SSH`) before it runs git. Each `GITHUB_*` value is checked against its pattern before it reaches an event, so a forged one records an empty field and a warning. A forged `GITHUB_ACTIONS` or `CI` changes the `source` label, and a refused push is then dropped with a warning instead of kept pending, as whenever `GITHUB_ACTIONS` or `CI` is set: the push still needs real credentials, and a local event is only as trusted as the user's.
    - Git config in the working tree: the helper refuses an origin rewritten by `insteadOf` or `pushurl`, and overrides `core.hooksPath`, `core.fsmonitor` and `core.sshCommand`; the dirty check runs with `core.fsmonitor=false`. `repo` is parsed from origin's URL and never stored with its credentials. The pending folder sits under the common git dir, not the tree: a symlinked folder is refused, each file is written to a temporary name and renamed, read back under the 64 KiB cap and re-validated, and a file that is not an event is kept and named in a warning, never pushed.
    - Concurrent pushes to the storage branch: the push is a non-force compare-and-swap that retries from the new tip with `overwrite=False`, so a racing writer loses nothing and an event the branch already holds counts as pushed. A path held by another event drops that event with a warning and retries once; removing a pushed pending file tolerates another worktree removing it first.
    - The CI token: each recording deploy job holds `contents: write` only behind the own-repo gate (`OWN_REPO`), and the declared rulesets keep it off the default branch and the release tags once the Settings app applies them. Neither the token push from `actions/checkout`'s persisted credentials nor the app's ruleset handling was checked against real GitHub.
- 2026-12-21, review fix: every git call of the record step (the run facts, `sha`, the dirty check, the lead-time `ls-remote` and fetches, the `Regressed-in` trailer read) now runs through the storage helper's scrubbed environment, so an inherited `GIT_DIR`, `GIT_WORK_TREE` or `GIT_SSH_COMMAND` cannot forge the event or run a program. The dirty check also turns off every configured clean filter, so a repo using Git LFS may record a stat-dirty file as `dirty: true`; a failed `git status` records `dirty: true` and warns. An event whose `changes` push it over 64 KiB keeps no lead time and warns, as a git failure does, so it never lands unreadable. The `insteadOf` refusal names the remote URLs without their credentials. A partial pending file over an hour old is removed. `bake-release-tags` now leaves pre-release tags out, so zerv's pre-release step can re-run and force-push its tag. A local deploy of a commit not yet on `origin` records that sha; the lead-time reader checks the commit exists before using it, so it needs no code change.
- 2026-12-21, follow-up: the `security.yml` storage-branch filter (`security_push_filter`) is removed, as the orphan storage branch holds no workflow file and GitHub runs a push's workflows from the pushed commit. `test_the_storage_branch_is_an_orphan_holding_only_events` pins that the branch has one root commit and only `deploys/` paths.
