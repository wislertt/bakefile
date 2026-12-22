# 07: Registry waits move from `check-deploy` into `settle`

Status: resolved

**Blocked by:** 02 (the `settle` phase).

## What to build

Every Library's wait for its upload to show on the Registry moves out of `check-deploy` into `settle`, so `check-deploy` keeps one check with no retry, as the spec's Decisions 5 and 9 say. This covers npm (Q21) and, by the same rule, PyPI and crates.io. npm's waits between Publish phases stay in part 1, since the next phase needs the last one on the Registry before it starts.

## Files

- `src/bakelib/spaces/lib/registry.py`: `check_registry_has_version()` gains a way to look up once, with no `Retry`; the retrying lookup stays for `settle`.
- `src/bakelib/spaces/node/lib.py`: `registry-has-version` in `check-deploy` without its `Retry`; a `settle` step on `deploy` for `npm` waits for every package of the last Publish phase with today's `Retry(NPM_RETRY_SECONDS, NPM_RETRY_LIMIT_SECONDS)`.
- `src/bakelib/spaces/python/lib.py`, `src/bakelib/spaces/rust/lib.py`: `registry-has-version` in `check-deploy` checks once; a `settle` step on `deploy` waits with today's `Retry(RETRY_SECONDS, RETRY_LIMIT_SECONDS)`, for every PyPI Registry and for `crates`.
- Tests of `deploy` and `check-deploy` for each stack, such as `tests/unit/bakelib/spaces/node/test_npm_deploy.py`.

## Acceptance criteria

- [x] `deploy --plan` shows the wait step in `settle`, after every part-1 step, for `npm`, `pypi`, `test-pypi` and `crates`.
- [x] `check-deploy` for each of them looks the version up once and fails at once when it, or a file of `dist/` for PyPI, is missing.
- [x] npm's waits between Publish phases are unchanged.
- [x] `local-npm` and other Registries get no `settle` step.
- [x] Under `bake -n` the `settle` step prints what it would check and makes no request, as the check does today.

## Tests

- Unit: the step lists of `deploy` and `check-deploy` per Registry, the single lookup in `check-deploy`, and the retry in `settle`, with the Registry lookup mocked.

## As built

- The `settle` step keeps the check's name, `registry-has-version`, in `deploy` as in `check-deploy`.
- `deploy --dry-run` uploads nothing, so it adds no `settle` step on any Registry.
- CI runs `bake deploy --registry pypi` without `--version`, so a PyPI `settle` step with no version waits for the one version the files in `dist/` carry, and fails when they carry several. Under `bake -n` it prints "Would check pypi for <package> at the version in dist/".
- crates.io's `deploy-version` context now covers `send` only, so `Cargo.toml` is restored before `settle` waits.
- 2026-12-20, final review fix: `bake deploy --registry crates` without `--version` already waits, since `deploy` resolves the version for a Registry that needs one before it builds the steps; a test now shows it. Only a direct `_get_deploy_steps()` call with no version skips the wait.
