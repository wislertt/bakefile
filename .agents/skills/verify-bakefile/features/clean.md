# Clean

`bake clean` removes everything git ignores, the `.venv` bake runs from included, except git repositories and one skip list, the default excludes (the local files of `_get_local_files()`, such as `.env`, plus `.scratch`, `.local`, `*.local`, `*.local.*`, the worktree folders, and in the root of a MetaBakebook each SubBakebook's folder). `bake clean --all` removes the default excludes too, and still keeps git repositories.

## Sub-features

- `clean` removes gitignored files and the `.venv` bake runs from, and keeps the default excludes.
- `clean-all` removes the default excludes as well.
- `clean-folders` checks that the default excludes stay at any depth of an ignored folder, except inside `.venv`, `node_modules` and `target`, which go whole, and that `bake clean` deletes nothing and says so when git ignores the project's own untracked bakefile or the whole folder. Driven by the **Clean** step of [monorepo.md](./monorepo.md), with the SubBakebooks' folders.

## How to get to it (user POV)

- `bake clean`, `bake clean --all`.

## Driving it with the sandbox shell

Preconditions:

- Covered by `tests/e2e/bakelib/test_clean.py` against the built wheel, `--all` and the default excludes included, so a full sweep takes `clean` and `clean-all` from CI's `test-e2e` and drives neither, only `clean-folders`. Drive `clean` only when a change touches `CleanUtils` and the e2e tests miss the case; a leetcode-py clone holds none of the default excludes, so `clean --all` there shows nothing `clean` does not.

- **Clean.** In the clone, after `bake test`, run `bake clean`. Exit code `0`; `git status --short --ignored` lists no `htmlcov/`, `.coverage` or `.venv/`.

## Gotchas

- `bake clean` and `bake clean --all` both delete the `.venv` the drive runs from; run them last, then rerun the Doctor before anything else.
