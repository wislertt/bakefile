# 11: zerv switches

Status: resolved

**What to build:** zerv builds its 8 wheels once through the managed `build.yml` and uploads them together by trusted publishing, so a release is never partial; crates.io uploads by trusted publishing too. The work happens in zerv's tracker; this ticket tracks it.

**Blocked by:** 04, 10

- [x] zerv's bakelib is bumped and synced; `_get_build_targets()` lists its 8 legs, and its own `publish-pypi.yml` matrix is gone
- [x] `_get_build_steps` overrides replace the private `Publisher` overrides (`maturin-build`, `sdist` and `libc-check` by target)
- [x] `publish-crates.yml` gets its token from `rust-lang/crates-io-auth-action`; its caller grants `id-token: write`
- [x] The CI crates check is `bake deploy --registry crates --dry-run`
- [x] Trusted publishers are registered: PyPI and TestPyPI for the workflows that deploy, crates.io for `cd.yml`
- [x] A real release shows all 8 wheels and the sdist at once on PyPI, and the crate on crates.io; `check-deploy` passes for each

## Comments

2026-12-14: done. zerv's `main` has `_get_build_targets()` and `_get_build_steps` (`maturin-build`, `libc-check`) in `scripts/mixins/wheel.py`, imports `PyPIPublisher` and `CratesPublisher` only for their class attributes, and has no `publish-pypi.yml`. `publish-crates.yml` became `deploy-crates.yml`, which gets its token from `rust-lang/crates-io-auth-action`; `cd.yml` grants `id-token: write`, and `ci.yml` calls it with `dry_run: true`, which runs `bake deploy --registry crates --dry-run`. `cd.yml` run 49191866319 released 0.8.57: 8 build legs, then `deploy-pypi` and `deploy-test-pypi` by trusted publishing, and `deploy-crates` published `zerv v0.8.57` with a trusted-publishing token. `bake check-deploy --version 0.8.57` with that run's `dist/` (8 wheels and the sdist) passed for `pypi` and `test-pypi`; `crates` passed, checking the version only.
