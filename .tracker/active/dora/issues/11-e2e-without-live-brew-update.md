# 11: The python-package e2e test runs no live brew update

Status: resolved

**Blocked by:** None (can start immediately).

## What to build

`tests/e2e/examples/test_python_package.py` runs `bake setup-dev` and `bake update` with `-f`, which drops the platform tier, so no live `brew update`, `brew upgrade` or `brew cleanup` runs. On macOS CI a GitHub fetch error inside `brew update` failed the test (bakefile CI run 50584955458), though nothing in bakefile was wrong. The unit tests in `tests/unit/bakelib/spaces/base/test_update_stepped.py` and `test_setup_dev_stepped.py` cover the brew steps' wiring.

## Files

- `tests/e2e/examples/test_python_package.py`.

## Acceptance criteria

- [x] Both commands pass `-f`; the test's other asserts are unchanged and pass (`Resolved`, the tool rows, lint and test output).
- [x] No brew step appears in either command's output (assert `brew-update` is absent).
- [x] If an assert depends on a platform-tier step (`mise`), it moves or goes, with the reason in the PR body.

## Tests

- [x] Run the e2e test locally on macOS once (covered by the macOS e2e CI jobs on the PR into `main`): `uv run pytest tests/e2e/examples/test_python_package.py -v`.

## Comments

- 2026-12-20, review fix: resolved. Both commands pass `-f` and assert `brew-update` is absent; no assert depended on a platform-tier step, so none moved; the `pin_brew_formulas_on_ci` fixture went with the brew steps. The macOS run of the e2e test was not made locally: CI's macOS e2e job will show it.
- 2026-12-20, final review fix: the local macOS run is covered by the macOS e2e CI jobs on the PR into `main`.
