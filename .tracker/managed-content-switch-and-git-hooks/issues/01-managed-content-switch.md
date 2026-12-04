# 01: Managed content switch on BaseSpace

**What to build:** Managed content is part of `BaseSpace` again, turned on by `bake_manage_content`, a class variable set in `bakefile.py` and off by default. Everything `ManagedContentSpace` holds folds back into `BaseSpace`; while the switch is off, bake hides the `mc` group, runs no managed-content step and leaves managed files and `bake.lock` alone. This also prepares the ground for every later ticket (spec: Managed content switch, user stories 1 to 14, 17 to 20; ADR 0015).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `bake_manage_content` is a class variable on `BaseSpace`, default off; no environment variable or settings source can set it
- [ ] The `mc` group and its `lock` and `sync` commands, managed files, managed values and gitignore templates, upstream and lines (with the shared entries) live on `BaseSpace`; the pre-commit config stays on `BaseSpace` for now
- [ ] The managed-content drift, sync, lock and refresh steps keep their names and checkpoints and are added only when the switch is on
- [ ] Switch off: `mc` hidden from `bake --help`; `bake mc sync` and `bake mc lock` exit with the "managed content is off" error naming how to turn it on
- [ ] Switch off: a project folder with managed files and a `bake.lock` is byte-identical after `lint`, `setup-dev` and `update`
- [ ] `ManagedContentSpace`, its exports and the leftover-flag load error are deleted; GitHub Actions, Renovate and DVC Spaces build on `BaseSpace`
- [ ] `TemplateSuite` and other test helpers work on `BaseSpace` with the switch on; the drift opt-out fixture is replaced by the switch where it now covers it
- [ ] This repo's `bakefile.py` sets the switch on and drops `ManagedContentSpace`; `bake mc sync` reports up to date
- [ ] Docs examples that build on `ManagedContentSpace` (the bakebook README) updated so they still import
