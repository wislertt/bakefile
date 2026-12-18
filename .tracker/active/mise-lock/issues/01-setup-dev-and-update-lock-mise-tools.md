# 01: `bake setup-dev` and `bake update` create and keep `mise.lock`

Status: resolved

**Blocked by:** None (can start immediately). Assumes the `jactionlint = "2.7.2"` pin (a separate PR) is on `main`, as the spec does.

**What to build:** A repo built on bakelib gets a `mise.lock` (plus its `.mise/locks/` dependency folders) the first time the maintainer runs `bake setup-dev` or `bake update`, with no Migration. After that, `bake setup-dev` installs the locked versions and upgrades nothing, and `bake update` is the only command that moves the lock. The lock works under mise-action's automatic `--locked`: `python` is a base mise tool so pipx tools install from their locked graphs, and `bake lint` no longer reformats the dependency folders. See the spec's "Where the lock is written and moved", "Python for pipx tools" and "The dependency folders".

- [x] The `mise-tools` setup-dev step runs `mise use` for each missing tool, then `mise lock` only when no `mise.lock` sits beside the mise config, then `mise install`, `mise doctor` and `mise list --local`; it no longer runs `mise upgrade`. `mise install` stays without `--locked`.
- [x] The `mise-upgrade` update step runs `mise use` for each missing tool, then `mise lock` only when no `mise.lock` exists, then `mise upgrade`; with no mise config it runs no `mise lock`.
- [x] `python` is among the base Space's mise tools, at `latest`; a repo that already lists it gains no `mise use`.
- [x] The `oxfmt` lint step's command excludes `'!.mise/locks/**'`; the managed `oxfmt.config.ts` is unchanged.
- [x] Nothing in the gitignore template or `bake clean` touches `mise.lock` or `.mise/locks/` (check; change only if something does).
- [x] Tests through the existing seams: `mise-tools` commands with and without a lock (prior art `test_base_space.py`), `mise-upgrade` commands with a lock, without one and without a mise config (prior art `test_update_stepped.py`), the `oxfmt` command (prior art `test_lint_phases.py`), and the `python` tool. No new seam.
- [x] Docs: the `mise-tools` and `mise-upgrade` rows of the Spaces page say what each now does, and the page gains a short note: commit `mise.lock` and `.mise/locks/`, and run `bake update` to move them.
- [x] No Migration, no lint check for a missing lock, no `lockfile_platforms`, no `MISE_LOCKED`, nothing added for a tool `mise upgrade` could not check (spec, Out of Scope and Decisions record).

## Comments

- 2026-12-18, implement: `create_missing_mise_lock` in `src/bakelib/utils/_mise.py` runs `mise lock` when `.mise.toml` or `mise.toml` sits in the working directory without a `mise.lock`; `mise-tools` calls it before `mise install` and drops `mise upgrade`, and `mise-upgrade` now runs `_upgrade_mise_tools` (`mise use` for missing tools, the lock, `mise upgrade`). `python` joined the base tools. The `oxfmt` step appends `"!.mise/locks/**"` (double quotes, like its glob; checked against real oxfmt, which then left a misformatted `aube-lock.yaml` alone). The gitignore template and `bake clean` (`git clean -X`) ignore neither `mise.lock` nor `.mise/locks/` (checked with `git check-ignore`), so they are unchanged. The test guard in `tests/unit/conftest.py` now also refuses `mise lock` outside a dry run. Evidence: `bake lint --all-tiers` passed (18 steps); `bake test` 6279 passed, 1 skipped, 3 xfailed, the changed files at 100% coverage.
