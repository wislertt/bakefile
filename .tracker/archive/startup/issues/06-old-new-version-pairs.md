# 06: Old/new version pairs

Status: resolved
Blocked by: 04

Spec: [../spec.md](../spec.md), "Compatibility contracts" and Testing Decisions seam 1.

## What to build

A script environment can pin a different bakefile than the global `bake`, so re-invocation must work in both directions. Cells on the ticket 04 setup, Ubuntu only:

- New first process, old re-invoked process: the checkout as the first process, the last PyPI release installed in the script environment.
- Old first process, new re-invoked process: the last PyPI release as the first process, the checkout installed in the script environment.

The "last release" is one constant, starting at 0.0.95, bumped by the release flow (or read from the latest tag at test time if that is simpler and stable).

## Acceptance criteria

- [x] Both directions run a command successfully with the right target Python and exit code.
- [x] Pre-run output appears exactly once in both directions.
- [x] The release constant has one home and the release flow (or a documented step) keeps it current.
- [x] Cells use the isolated uv cache, with the PyPI download cached across cells in one run.

## Comments

- 2026-12-06: Cells in `tests/e2e/startup/test_version_pairs.py`, both directions (`new_first`, `old_first`): `bake where` runs in the script env with the expected version and prefix, `bake fail` exits 3, `bakefile env greeting` prints `Using:` once. The last release is not a constant: `last_release()` in `tests/utils/startup_e2e.py` reads the newest `vX.Y.Z` tag reachable from `HEAD` (0.0.96 today), so a release moves it with no step; the `test-startup` job already checks out with `fetch-depth: 0`. The wheel is downloaded once per run into a folder shared by xdist workers; its dependencies still go through each sandbox's own uv cache. Verified locally on macOS with the Ubuntu marker removed; the Ubuntu run itself is only in CI. A release first process writes no trace, so `old_first` cells check the re-invoked side only and record no wall time. When the launcher lands (08, 09), these cells cover the new first process; nothing here depends on it.
