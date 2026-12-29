# No shared fake-executable helper in `tests/utils`

Label: Repeated work
Seen: 2026-12-21

`tests/integration/fixtures/bakelib/test_deploy_event_changes.py` hand-writes a fake `gh`: a POSIX shebang script plus `gh.cmd` for Windows. `tests/integration/fixtures/bake/test_run_docs.py:81` and `tests/unit/bakelib/spaces/github_settings/test_github_settings_setup_dev.py:68` write their own too.
