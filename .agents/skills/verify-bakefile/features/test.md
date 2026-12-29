# Test

`bake test` runs the Space's test steps; for a Python Space that is pytest with coverage.

## Sub-features

- `test-example` tests bakefile's own `examples/python-package` copy.
- `test-downstream` tests a set-up clone of a real downstream.
- `test-quick` picks the quick or the full unit tests by tier, once a bakebook lists `QuickTestSpace`.

## How to get to it (user POV)

- `bake test`.

## Driving it with the sandbox shell

Preconditions:

- `lint` passed in `$RUN/leetcode-py`.

- **Test.** Run `nice -n 19 bake test > "$RUN/evidence/test.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/test.log"`. Exit code `0`, the summary ends `✓ test  1 passed`, pytest reports no failures; `.coverage`, `coverage.xml` and `htmlcov/` exist.

- **Quick tier.** Add the class to the clone's bakebook: `sed -i.bak -e 's/^    PythonLibSpace,$/    PythonLibSpace,\n    QuickTestSpace,/' bakefile.py && rm bakefile.py.bak`. The dry runs below print each pytest command and run no test.
    - `bake -n test > "$RUN/evidence/test-quick.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/test-quick.log"`: exit code `0`, one pytest command, with `-m "not slow"` and no `--cov`.
    - `bake -n test --tier unit`, into `test-quick-unit.log`: exit code `0`, one pytest command, with `--cov=src` and no `-m`.
    - `bake test --plan`, into `test-quick-plan.log`: exit code `0`, the tier line starts with `quick`, the default, and `pytest-unit` is selected.
    - Then `git restore bakefile.py`.

## Gotchas

- leetcode-py replaces the `pytest-unit` step without a `_get_quick_tests()` of its own, so its quick command runs `tests/`, not `tests/ leetcode/`. That is what the docs say to expect, not a defect.
- leetcode-py's suite runs for minutes on all cores; run it alone, not beside the e2e tests.
