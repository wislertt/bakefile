# Space design

The Spaces: the bakebook classes a repo inherits to get its lint, setup and update tasks.

## Principles

1. **`bake lint` is run until it passes.** A built-in format step that finds something wrong fixes it and fails the run (`_check_or_fix` in `base/_lint.py`), the same locally, under pre-commit and in CI. When another run gets past a problem, leave it: add no ordering, retries or if/else to finish in one run, because that logic would have to be repeated for every formatter and linter. Add code only when running again never passes, or gives a wrong result.
