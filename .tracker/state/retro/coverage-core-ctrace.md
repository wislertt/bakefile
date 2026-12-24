# Per-test coverage on Python 3.15 needs `COVERAGE_CORE=ctrace`

Label: Tool economy
Seen: 2026-12-23

On Python 3.15, `--cov-context=test` credits a line only to the first test that ran it. `COVERAGE_CORE=ctrace` lists every test that covers a line. Belongs in `tests/README.md`, which `beta/5/secrets` changes.
