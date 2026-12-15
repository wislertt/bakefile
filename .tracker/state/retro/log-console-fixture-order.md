# `log_console` resets `github_actions`

Label: Navigation
Seen: 2026-12-15
Missed: 0

The `log_console` fixture (`tests/unit/conftest.py`), which `real_ctx` requests, sets `bake_settings.github_actions` to False, so a fixture that sets it True must request `log_console` to run after it.
