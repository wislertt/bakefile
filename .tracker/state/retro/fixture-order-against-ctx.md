# A fixture that undoes `ctx` must request it

Label: Navigation
Seen: 2026-12-23
Seen: 2026-12-24

In `tests/integration/fixtures/bakelib/test_release_age.py`, a fixture that removes a variable `ctx` sets must request `ctx`: with `usefixtures` it ran first and the test passed for the wrong reason.

Fix: add to `tests/README.md`: "A fixture that undoes what `ctx` sets must request `ctx`; `usefixtures` runs it first."
