# The deploy event integration tests are slow on a busy machine

Label: Tool economy
Seen: 2026-12-22

Six deploy event files under `tests/integration/fixtures/bakelib/` (88 tests) took 10 minutes with `-n 2` on a machine at load 28.
