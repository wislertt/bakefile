# No shared fake-executable helper in `tests/utils`

Label: Repeated work
Seen: 2026-12-21

`tests/integration/fixtures/bakelib/test_deploy_event_changes.py` hand-writes a fake `gh`: a POSIX shebang script plus `gh.cmd` for Windows.
