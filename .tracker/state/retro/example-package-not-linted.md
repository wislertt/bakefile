# Nothing lints the example package as checked in

Label: Automated checks
Seen: 2026-12-24

Nothing lints `examples/python-package`, so its `uv.lock` went stale and its `pyproject.toml` unsorted on `main`. The silent fixes of the old `bake lint` hid both from `tests/e2e/examples/`.
