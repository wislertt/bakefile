# 01: The Deployable class tree, with stepped `build`, `deploy`, `bd` and `check-deploy`

Status: resolved

**What to build:** A Service project subclasses `BaseDeployableSpace` (no version) or `BaseVersionedDeployableSpace` (`--version` on `build`, `bd` and `check-deploy`) and gets `build`, `deploy`, `bd` and `check-deploy` as stepped commands it grows by name through their builders. `bd` is a join of `build` and `deploy`; the versioned `bd` resolves the version once and passes it to both. See the spec's "Classes", "The commands" and "Options and joins".

**Blocked by:** None (can start immediately)

- [x] `build`, `deploy`, `bd` and `check-deploy` are stepped commands with builders; `--plan`, `--include` and `--exclude` work on each, and `bd`'s plan shows both members' steps
- [x] `fail_fast` is on for `build`, `deploy` and `bd`, off for `check-deploy`; no tiers are declared
- [x] The versioned `bd --version` resolves the version once; without `--version`, `check-deploy` resolves it the way `build` does
- [x] `check-deploy` with no steps prints "No checks for this project." and passes
- [x] `assert-deploy` is renamed to `check-deploy` with no alias; help reads "Check that the deployment succeeded and is healthy"
- [x] `BaseServiceUtils` is a deprecated alias of `BaseDeployableSpace` under a Migration with an expiry; `BaseVersionedServiceSpace` is renamed to `BaseVersionedDeployableSpace` with no alias
- [x] A builder taking an unknown option fails with Python's `unexpected keyword argument`; a Space adding an option relays it through `**options`
- [x] Tests at the commands seam (CLI, subprocess mocked) cover the above
- [x] The bakebook README and the Spaces docs page describe the tree, the commands and the rename
