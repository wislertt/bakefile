# 11: zerv switches

Status: ready-for-human

**What to build:** zerv builds its 8 wheels once through the managed `build.yml` and uploads them together by trusted publishing, so a release is never partial; crates.io uploads by trusted publishing too. The work happens in zerv's tracker; this ticket tracks it.

**Blocked by:** 04, 10

- [ ] zerv's bakelib is bumped and synced; `_get_build_targets()` lists its 8 legs, and its own `publish-pypi.yml` matrix is gone
- [ ] `_get_build_steps` overrides replace the private `Publisher` overrides (`maturin-build`, `sdist` and `libc-check` by target)
- [ ] `publish-crates.yml` gets its token from `rust-lang/crates-io-auth-action`; its caller grants `id-token: write`
- [ ] The CI crates check is `bake deploy --registry crates --dry-run`
- [ ] Trusted publishers are registered: PyPI and TestPyPI for the workflows that deploy, crates.io for `cd.yml`
- [ ] A real release shows all 8 wheels and the sdist at once on PyPI, and the crate on crates.io; `check-deploy` passes for each
