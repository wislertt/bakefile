# Clean

`bake clean` removes gitignored files, the `.venv` bake runs from included, except the default excludes (the local files of `_get_local_files()`, such as `.env`, plus `.scratch`, `.local`, `*.local`, `*.local.*` and the worktree folders); `bake clean --all` removes the default excludes too.

## Sub-features

- `clean` removes gitignored files and the `.venv` bake runs from, and keeps the default excludes at any depth of an ignored folder; a `.venv`, `node_modules` or `target` folder goes whole apart from git repositories in it. In a folder that git ignores as a whole, it deletes nothing and says so. In the root of a MetaBakebook, the default excludes include each SubBakebook's folder (covered by `tests/integration/fixtures/bakelib/test_meta_clean.py`).
- `clean-all` removes the default excludes as well.

## How to get to it (user POV)

- `bake clean`, `bake clean --all`.

## Driving it with the sandbox shell

Preconditions:

- Covered by `tests/e2e/bakelib/test_clean.py` against the built wheel, `--all` and the default excludes included, so a full sweep takes `clean` and `clean-all` from CI's `test-e2e` and drives neither. Drive `clean` only when a change touches `CleanUtils` and the e2e tests miss the case; a leetcode-py clone holds none of the default excludes, so `clean --all` there shows nothing `clean` does not.

- **Clean.** In the clone, after `bake test`, run `bake clean`. Exit code `0`; `git status --short --ignored` lists no `htmlcov/`, `.coverage` or `.venv/`.

## Gotchas

- `bake clean` and `bake clean --all` both delete the `.venv` the drive runs from; run them last, then rerun the Doctor before anything else.
