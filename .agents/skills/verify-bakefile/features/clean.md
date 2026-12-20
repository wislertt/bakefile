# Clean

`bake clean` removes gitignored files except the default excludes; `bake clean --all` removes them all, the `.venv` bake runs from included.

## Sub-features

- `clean` removes gitignored files but keeps `.venv`.
- `clean-all` removes the `.venv` bake runs from as well.

## How to get to it (user POV)

- `bake clean`, `bake clean --all`.

## Driving it with the sandbox shell

Preconditions:

- Covered by `tests/e2e/bakelib/test_clean.py` against the built wheel; drive it only when a change touches `CleanUtils` and the e2e tests miss the case.

- **Clean.** In the clone, after `bake test`, run `bake clean`. Exit code `0`; `git status --short --ignored` lists no `htmlcov/` or `.coverage`, and `.venv/` stays.

## Gotchas

- `bake clean --all` deletes the `.venv` the drive runs from; run it last, then rerun the Doctor before anything else.
