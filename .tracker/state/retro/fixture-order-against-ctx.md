# A fixture that undoes `ctx` must request it

Label: Navigation
Seen: 2026-12-23

In `tests/integration/fixtures/bakelib/test_release_age.py`, a fixture that removes a variable `ctx` sets must request `ctx`: with `usefixtures` it ran first and the test passed for the wrong reason. Belongs in `tests/README.md`, which `beta/5/secrets` changes.
