# `xfail_on_local_failure` hides a changed uv call count locally

Label: Automated checks
Seen: 2026-12-17

`xfail_on_local_failure` in `tests/integration/fixtures/bake/test_find_python.py` (lines 70 and 137) turns a changed uv call count into an xfail on a dev machine, so it fails only in CI.
