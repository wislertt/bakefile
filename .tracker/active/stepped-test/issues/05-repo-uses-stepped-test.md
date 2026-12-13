# 05: This repo uses the stepped `test`

Status: ready-for-agent

**What to build:** bakefile's own `bake test`, `bake test-integration` and `bake test-e2e` run as the stepped `test` and its shortcuts, with the same suites and options as today, so `test.yml` does not change.

**Blocked by:** 04

- [ ] `bakefile.py`'s `test`, `test-integration` and `test-e2e` overrides move into `_get_test_steps`: xdist on for every suite, no coverage for e2e, as today
- [ ] `bake test`, `bake test-integration` and `bake test-e2e` run the same pytest commands as before (check with `--plan` and `bake -n`)
- [ ] `.github/workflows/test.yml` is unchanged and its jobs still pass
- [ ] `CONTRIBUTING.md`, `AGENTS.md` and `tests/README.md` still read right (the commands keep their names)
- [ ] `bake lint --all-tiers`, `bake test` and `bake test-integration` pass
