# 12: Docs, ADR and release notes for shaping stepped commands

**What to build:** The docs, ADR 0013 and the release notes describe how a project shapes a stepped command: adding tiers and checkpoints, rebuilding the collection, extending a parent's step, and `--all-tiers` in CI (spec: Shaping stepped commands, Docs and release notes).

**Blocked by:** 10, 11

**Status:** ready-for-agent

- [ ] ADR 0013 rewritten to the final model, with no amendment section: adding tiers, `before=` on tiers and checkpoints and why it differs from steps, the rebuild for remove, rename and reorder, and `--all-tiers` in CI
- [ ] ADR 0013's Considered Options add: replacing the whole tier tuple, remove, rename and reorder operations, a reserved `--tier all`, keeping `--slow` in CI, and tier names in `--help` read from the steps hook
- [ ] Stepped commands docs cover `add_tier`, `before=`, `--all-tiers`/`-a`, the rebuild with an example, and the two ways to extend a parent's step (a new step that waits for it, preferred; wrapping `run`, with the caveat that the wrapper returns the wrapped `Skip` or `Warn`)
- [ ] Docs and examples that show `bake lint --slow` for CI or the old tier-naming help are updated
- [ ] The glossary's Lint step entry checked against tiers a project adds
- [ ] Release notes cover CI running `bake lint --all-tiers`, `add_tier`, `before=`, `-a`, and the tier-neutral `-s`, `-f` and `--tier` help
