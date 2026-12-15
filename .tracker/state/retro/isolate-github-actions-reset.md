# Each new GitHub Actions setting needs a test reset

Label: Automated checks
Seen: 2026-12-15
Missed: 0

A new `BakeSettings` field read from a GitHub Actions variable (`github_event_name` in `src/bake/utils/settings.py`) needs a reset in `isolate_github_actions` (`tests/utils/fixtures.py`), or a CI `pull_request` run leaks into unit tests.
