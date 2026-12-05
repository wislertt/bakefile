# 08: Sub bakebooks skip repo-root managed files

**What to build:** A sub bakebook with managed content on writes no repo-level files (`.gitignore`, `oxfmt.config.ts`, and `bake.lock` when nothing is left), and says once that repo-level content is left to the root bakebook, so a company Space can turn managed content on without its sub bakebooks littering service directories (spec: Root and sub bakebooks, user stories 53, 54, 58 to 65, 72).

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] Each managed file declares where it belongs: the repo root (default) or the bakebook's directory; every managed file declared today keeps the repo-root default
- [ ] In a sub bakebook the assembled managed files leave out repo-root files, so `bake mc sync`, the drift check, lock and refresh see only files that belong in its directory
- [ ] A sub bakebook on `BaseSpace` with the switch on writes no `.gitignore`, no `oxfmt.config.ts` and no `bake.lock`, and adds no managed-content steps
- [ ] A sub bakebook that declares a file belonging in its directory syncs it and writes its own `bake.lock`
- [ ] `bake setup-dev` and `bake update` in a sub bakebook with the switch on print one line saying repo-level content is left to the root bakebook
- [ ] The switch is not forced off in a sub bakebook
- [ ] `bake lint` in a sub bakebook still runs oxfmt, which picks up the root `oxfmt.config.ts`
- [ ] A root bakebook behaves exactly as before: same files, steps and `bake.lock`
- [ ] Tests run the stepped commands and sync from a subfolder of a temporary repo (prior art: the sync tests that run in a temporary project folder, the fixed-point step tests)
