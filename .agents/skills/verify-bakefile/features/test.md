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
    - `bake -n test > "$RUN/evidence/test-quick.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/test-quick.log"`: exit code `0`, one pytest command, on `tests/ leetcode/` as in the full run, with `-n auto`, `--ignore=tests/e2e`, `-m "not slow"`, `--junitxml` in a temporary folder and `-o junit_duration_report=total`, and no `--cov`.
    - `bake -n test --tier unit`, into `test-quick-unit.log`: exit code `0`, one pytest command, with `--cov=src`, no `-m` and no `--junitxml`.
    - `bake test --plan`, into `test-quick-plan.log`: exit code `0`, the tier line starts with `quick`, the default, and `pytest-unit` is selected.
    - Then `git restore bakefile.py`.

## Gotchas

- leetcode-py's suite runs for minutes on all cores; run it alone, not beside the e2e tests.
