# Lint needs a third format run after ruff-check drops an import

Label: Automated checks
Seen: 2026-12-16

In `src/bakelib/spaces/python/space.py` `ruff-format` runs before `ruff-check`, so when `ruff-check` removes a file's only import, `bake lint` still exits 1 after its rerun. `ruff-check` now fixes with `--fix-only`; the order is unchanged.
