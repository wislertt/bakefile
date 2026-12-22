# Launcher and logging CLI tests depend on test order

Label: Automated checks
Seen: 2026-12-17
Seen: 2026-12-22 (`2026-12-22-load-bakebook-in-its-folder.md`)

Two tests in `tests/unit/_bake_launcher/test_cli.py` fail when pytest runs only `tests/unit/bake/manage`, `tests/unit/bake/cli/common`, `tests/unit/_bake_launcher` and `tests/unit/bake/bakebook/test_get.py` together with `-n auto`.

Three tests of `tests/unit/bake/bakebook/test_lazy_setup_logging_cli.py` fail when `tests/unit/bake/cli` runs before them in one process (`uv run pytest tests/unit/bake/cli tests/unit/bake/bakebook`); they pass alone and in `bake test`.
