# `xfail_on_local_failure` hides a changed uv call count locally

Label: Automated checks
Seen: 2026-12-17

`xfail_on_local_failure` in `tests/unit/bake/manage/test_find_python.py` turns a changed uv call count into an xfail on a dev machine, so it fails only in CI.
