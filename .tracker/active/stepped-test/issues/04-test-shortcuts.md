# 04: Shortcuts `test-integration`, `test-e2e` and `test-all`

Status: ready-for-agent

**What to build:** `bake test-integration`, `bake test-e2e` and `bake test-all` run `test` with their tier preset (all tiers for `test-all`). Each takes `--plan` and `--durations` and nothing else; its help says to use `bake test` for any other flag. See the spec's Implementation Decision on shortcuts; the PoC in `../poc/` has the shape.

**Blocked by:** 03

- [ ] The three shortcuts are hand-written plain commands on the base Space that forward to `test` with `--tier integration`, `--tier e2e` or every tier
- [ ] `--plan` and `--durations` are forwarded; `--help` lists only those two, and the help line names `bake test` for other flags
- [ ] A shortcut whose tier has no step prints the nothing-to-run message and exits 0
- [ ] PythonSpace's plain `test-integration` and `test-all` overrides go, with the pytest-only `-v/--verbose`
- [ ] Tests at the CLI seam cover each shortcut's commands, `--plan`, `--durations` and `--help`
- [ ] The Spaces docs page lists the shortcuts and what each equals
