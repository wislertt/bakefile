# 01: One list of local files for `bake clean` and `.worktreeinclude`

**What to build:** a bakebook lists its local files once. `bake clean` keeps them, and a managed `.worktreeinclude` at the repo root carries them into new worktrees. Build it as `../spec.md` says.

**Blocked by:** None (can start immediately).

Status: ready-for-agent

## Files

- `src/bakelib/bakebooks/misc/clean.py`: `_get_local_files()`, and `_get_default_exclude_patterns()` built on it, in the spec's shape.
- `src/bakelib/managed_content/engine.py`: `comment_header()` accepts `.worktreeinclude` (`_HASH_COMMENT_NAME`).
- `src/bakelib/spaces/base/_managed_content.py`, and a new template in `src/bakelib/spaces/base/managed/`.
- Unchanged: `managed/gitignore`, `_get_gitignore_lines()` and `src/bakelib/spaces/dvc/space.py`.
- This repo's own `.worktreeinclude` and `bake.lock`, written by `bake update-expected`.
- Docs: `docs/site/bakelib/managed-content.mdx`, `docs/site/bakelib/spaces.mdx`, `src/bake/bakebook/README.md`, and the `clean.md` and `managed-content.md` pages in `.agents/skills/verify-bakefile/features/`.

## Acceptance criteria

- [ ] The default excludes of `bake clean` hold all seven patterns of today: `.env`, `.scratch`, `.local`, `*.local`, `*.local.*`, `.worktrees`, `.claude/worktrees`.
- [ ] `bake mc sync` writes `.worktreeinclude` with the six default local files, sorted, and keeps the `repo` block on a second sync.
- [ ] An entry a Space adds in `_get_local_files()` reaches both outputs.
- [ ] The rendered file holds no clean-only pattern and, with `DvcSpace`, no `.dvc` or tracked data path.
- [ ] Git ignores a sample of every listed file under the rendered `.gitignore`, which has not changed.
- [ ] A one-line comment says why `fnox.local.toml` is listed beside `*.local.toml`.
- [ ] A non-root bakebook writes no `.worktreeinclude`.
- [ ] The docs cover each point under "Docs" in the spec.

## Tests

- Clean: in `tests/unit/bakelib/bakebooks/misc/`, and `tests/unit/bakelib/spaces/dvc/test_dvc_space.py` for the DVC case.
- Header: `tests/unit/bakelib/managed_content/test_engine.py`.
- Template: the two expected files, through `test_templates.py`.
- Sync, extension and `git check-ignore`: `tests/unit/bakelib/spaces/base/test_managed_content.py`.

## Overlaps

Merges first of the three features: it is the smallest.

- `design-principles-factory`: `bake.lock` only. After a merge, run `bake update-expected` instead of merging the lock by hand.
- `release-age-delay`: `spaces.mdx`, `managed-content.mdx` and `src/bake/bakebook/README.md`, in other sections.
- The arbitre and `deploy-report-*` backlog items, built now in their own worktrees: `spaces.mdx`, in other sections.

## Comments
