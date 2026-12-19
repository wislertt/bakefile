# 07: npm waits in `settle`, not `check-deploy`

Status: needs-info

**Waits for the user's Q21.** Not decided: build nothing until the maintainer answers.

**Blocked by:** 02 (the `settle` phase).

## What to build

If Q21 is accepted: npm's wait for its last Publish phase to show on the Registry moves out of `check-deploy` into `settle`, so `check-deploy` keeps one check with no retry, as the spec's Decision 5 says `check-deploy` should. The waits between Publish phases stay in part 1, since the next phase needs the last one on the Registry before it starts.

## Files

- `src/bakelib/spaces/node/lib.py`: `_get_check_deploy_steps()` keeps `registry-has-version` without its `Retry`; a `settle` step on `deploy` for the `npm` Registry waits for every package of the last Publish phase, with today's `Retry(NPM_RETRY_SECONDS, NPM_RETRY_LIMIT_SECONDS)`.
- `tests/unit/bakelib/spaces/node/test_npm_deploy.py` and the tests of `check-deploy` for npm.

## Acceptance criteria

- [ ] `deploy --registry npm --plan` shows the wait step in `settle`, after every Publish phase.
- [ ] `check-deploy --registry npm` checks once and fails at once when a package is missing.
- [ ] The waits between Publish phases are unchanged.
- [ ] A Registry other than `npm` gets no `settle` step.

## Tests

- Unit: the step lists of `deploy` and `check-deploy` for `npm` and `local-npm`, and the check's single lookup with the Registry lookup mocked.

## Comments

- 2026-12-19: Python and crates.io checks also wait: their `registry-has-version` steps call `check_registry_has_version`, which retries (`src/bakelib/spaces/lib/registry.py`). Q21 names npm only; whether they move too is for the maintainer.
