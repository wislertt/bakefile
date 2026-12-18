# 02: CI's mise can read the lock, and bakefile adopts its own

Status: ready-for-agent

**Blocked by:** 01

**What to build:** Every `setup-mise` step bakelib writes requires a mise new enough to read the lock the Mac writes, so a cached old mise cannot fail on the lock format. Then bakefile itself adopts the lock through its own `bake update`, and a pull request's CI passes on Linux, macOS and Windows with mise-action's `mise install --locked`. See the spec's "CI templates" and Testing Decisions' "By hand before release".

- [x] The `setup-mise` step of the managed `lint.yml`, `test.yml`, `build.yml` and the generated deploy jobs carries `with: min_version: "2026.12.9"` as fixed text, not an editable block. The deploy jobs keep `cache: false`; the cache key is unchanged.
- [x] The workflow snapshots (`.expected`) show `min_version` in every `setup-mise` step, deploy jobs included, regenerated with `bake update-expected`.
- [x] bakefile's own `.github/workflows` are resynced, and its own `bake update` writes `mise.lock` and `.mise/locks/`, committed in this ticket's branch.
- [ ] By hand: the pull request's CI passes on all three operating systems, with `mise install --locked` in the mise-action logs.
- [x] Record in the spec's Further Notes whether `mise upgrade` removes the old version's dependency folder (`lockfile_auto_prune`), the spec's one open check; act on it only if it breaks a locked install.

## Comments

- 2026-12-18, implement: `lint.yml`, `test.yml`, `build.yml` and `SETUP_STEPS` in `_deploy_jobs.py` give `setup-mise` `min_version: "2026.12.9"` as fixed text; `test_workflow_setup_mise_steps_require_a_mise_that_reads_the_lock` in `test_templates.py` checks every bakelib-written `setup-mise` step in the snapshots. bakefile adopted the lock with `bake update -n --include mise-upgrade` (added `python = "latest"`, wrote `mise.lock` at lockfile version 5 and six `.mise/locks/` folders, 160 targets), then `bake setup-dev -n --include mise-tools` left the lock unchanged. Evidence: `bake lint --all-tiers` passed (18 steps, no file changed); `bake test` 6337 passed, 1 skipped, 3 xfailed.
