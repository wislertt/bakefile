# An assert on a subprocess result with no message hides the tool's error in CI

Label: Tool economy
Seen: 2026-12-23

The asserts in `tests/e2e/registry/test_publish_auth.py` had no message, so pytest shortened the output and hid uv's error in the CI logs. They now print the whole output.
