# Launcher CLI tests depend on test order

Label: Automated checks
Seen: 2026-12-17

Two tests in `tests/unit/_bake_launcher/test_cli.py` fail when pytest runs only `tests/unit/bake/manage`, `tests/unit/bake/cli/common`, `tests/unit/_bake_launcher` and `tests/unit/bake/bakebook/test_get.py` together with `-n auto`.
