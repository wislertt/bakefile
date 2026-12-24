# Unit tests fail with `NO_COLOR` and `COLUMNS` set

Label: Automated checks
Seen: 2026-12-23

8 unit tests in `tests/unit/bake/cli/`, `tests/unit/bake/ui/run/test_run.py` and `tests/unit/bakelib/spaces/deploy_events/test_terminal.py` fail with both variables set. No fixture unsets them.
