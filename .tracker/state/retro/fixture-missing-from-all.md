# ruff removes a shared fixture missing from `__all__`

Label: Automated checks
Seen: 2026-12-23

The commit hook's `ruff check --fix` removes a fixture imported into `tests/conftest.py` but missing from its `__all__`, and the hook then passes on the second commit with the tests broken. `tests/README.md` does not say to add a fixture to both.
