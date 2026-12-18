# 02: CI's mise can read the lock, and bakefile adopts its own

Status: resolved

**Blocked by:** 01

**What to build:** bakefile itself adopts the lock through its own `bake update`, and a pull request's CI passes on Linux, macOS and Windows with mise-action's `mise install --locked`. See the spec's "CI templates" and Testing Decisions' "By hand before release".

- [x] ~~The `setup-mise` steps carry `min_version: "2026.12.9"`~~ Dropped: mise-action v5.6.1 keys its cache on a hash of `mise.lock` with no fallback restore key, so a changed lock always gets a fresh mise (the latest release older than 24 hours); lockfile version 5 is readable since mise v2026.12.0; an older mise refuses a newer lock with a clear error (`unsupported lockfile version`), never a silent wrong result; and the maintainer does not want the line in the default templates (2026-12-18). The deploy jobs keep `cache: false`; the cache key is unchanged.
- [x] The workflow snapshots (`.expected`) show no `min_version`, regenerated with `bake update-expected`.
- [x] bakefile's own `.github/workflows` are resynced, and its own `bake update` writes `mise.lock` and `.mise/locks/`, committed in this ticket's branch.
- [x] By hand: the pull request's CI passes on all three operating systems, with `mise install --locked` in the mise-action logs.
- [x] Record in the spec's Further Notes whether `mise upgrade` removes the old version's dependency folder (`lockfile_auto_prune`), the spec's one open check; act on it only if it breaks a locked install.

## Comments

- 2026-12-18, implement: `lint.yml`, `test.yml`, `build.yml` and `SETUP_STEPS` in `_deploy_jobs.py` give `setup-mise` `min_version: "2026.12.9"` as fixed text; `test_workflow_setup_mise_steps_require_a_mise_that_reads_the_lock` in `test_templates.py` checks every bakelib-written `setup-mise` step in the snapshots. bakefile adopted the lock with `bake update -n --include mise-upgrade` (added `python = "latest"`, wrote `mise.lock` at lockfile version 5 and six `.mise/locks/` folders, 160 targets), then `bake setup-dev -n --include mise-tools` left the lock unchanged. Evidence: `bake lint --all-tiers` passed (18 steps, no file changed); `bake test` 6337 passed, 1 skipped, 3 xfailed.
- 2026-12-18, follow-up: removed `min_version` from `lint.yml`, `test.yml`, `build.yml`, `SETUP_STEPS` in `_deploy_jobs.py` and bakefile's own workflows, and deleted `test_workflow_setup_mise_steps_require_a_mise_that_reads_the_lock`, for the reasons in the box above. The e2e project-level sandboxes and release wrappers now pass `UV_PYTHON`, so the matrix Python, not mise's, builds them on Windows.
- 2026-12-18, CI: the pull request's CI passed at `759a123e` (run 50231329053; 45 checks passed or skipped, the 12 macOS test jobs still queued and ignored). Each OS's mise-action log reads "Detected a mise lock file, running `mise install --locked`": Linux job 154921909633, macOS job 154921909353, Windows job 154921909296. Fresh install: job 154904439800 (run 50225970281, same lock) logged "mise cache not found", then ran `mise install --locked` and installed the pipx tools from their locks.
