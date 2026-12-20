# Test

`bake test` runs the Space's test steps; for a Python Space that is pytest with coverage.

## Sub-features

- `test-example` tests bakefile's own `examples/python-package` copy.
- `test-downstream` tests a set-up clone of a real downstream.

## How to get to it (user POV)

- `bake test`.

## Driving it with the sandbox shell

Preconditions:

- `lint` passed in `$RUN/leetcode-py`.

- **Test.** Run `nice -n 19 bake test > "$RUN/evidence/test.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/test.log"`. Exit code `0`, the summary ends `✓ test  1 passed`, pytest reports no failures; `.coverage`, `coverage.xml` and `htmlcov/` exist.

## Gotchas

- leetcode-py runs about 26,000 tests in under a minute on all cores; run it alone, not beside the e2e tests.
