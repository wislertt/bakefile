# 01: `bake setup-dev` and `bake update` create and keep `mise.lock`

Status: ready-for-agent

**Blocked by:** None (can start immediately). Assumes the `jactionlint = "2.7.2"` pin (a separate PR) is on `main`, as the spec does.

**What to build:** A repo built on bakelib gets a `mise.lock` (plus its `.mise/locks/` dependency folders) the first time the maintainer runs `bake setup-dev` or `bake update`, with no Migration. After that, `bake setup-dev` installs the locked versions and upgrades nothing, and `bake update` is the only command that moves the lock. The lock works under mise-action's automatic `--locked`: `python` is a base mise tool so pipx tools install from their locked graphs, and `bake lint` no longer reformats the dependency folders. See the spec's "Where the lock is written and moved", "Python for pipx tools" and "The dependency folders".

- [ ] The `mise-tools` setup-dev step runs `mise use` for each missing tool, then `mise lock` only when no `mise.lock` sits beside the mise config, then `mise install`, `mise doctor` and `mise list --local`; it no longer runs `mise upgrade`. `mise install` stays without `--locked`.
- [ ] The `mise-upgrade` update step runs `mise use` for each missing tool, then `mise lock` only when no `mise.lock` exists, then `mise upgrade`; with no mise config it runs no `mise lock`.
- [ ] `python` is among the base Space's mise tools, at `latest`; a repo that already lists it gains no `mise use`.
- [ ] The `oxfmt` lint step's command excludes `'!.mise/locks/**'`; the managed `oxfmt.config.ts` is unchanged.
- [ ] Nothing in the gitignore template or `bake clean` touches `mise.lock` or `.mise/locks/` (check; change only if something does).
- [ ] Tests through the existing seams: `mise-tools` commands with and without a lock (prior art `test_base_space.py`), `mise-upgrade` commands with a lock, without one and without a mise config (prior art `test_update_stepped.py`), the `oxfmt` command (prior art `test_lint_phases.py`), and the `python` tool. No new seam.
- [ ] Docs: the `mise-tools` and `mise-upgrade` rows of the Spaces page say what each now does, and the page gains a short note: commit `mise.lock` and `.mise/locks/`, and run `bake update` to move them.
- [ ] No Migration, no lint check for a missing lock, no `lockfile_platforms`, no `MISE_LOCKED`, nothing added for a tool `mise upgrade` could not check (spec, Out of Scope and Decisions record).

## Comments
