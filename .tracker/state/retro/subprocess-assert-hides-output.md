# An assert on a subprocess result with no message hides the tool's error in CI

Label: Tool economy
Seen: 2026-12-23
Seen: 2026-12-23

The asserts in `tests/e2e/registry/test_publish_auth.py` had no message, so pytest shortened the output and hid uv's error in the CI logs. They now print the whole output.

`StartupSandbox.run` (`tests/utils/startup_e2e.py`) shows only the exit code when `uv add` fails, not what uv printed. `tests/e2e/bakelib/test_clean.py` failed that way once, and passed on rerun.
