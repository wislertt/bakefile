# 01: One list of local files for `bake clean` and `.worktreeinclude`

**What to build:** a bakebook lists its local files once. `bake clean` keeps them, and a managed `.worktreeinclude` at the repo root carries them into new worktrees. Build it as `../spec.md` says.

**Blocked by:** None (can start immediately).

Status: resolved

## Files

- `src/bakelib/bakebooks/misc/clean.py`: `_get_local_files()`, and `_get_default_exclude_patterns()` built on it, in the spec's shape.
- `src/bakelib/managed_content/engine.py`: `comment_header()` accepts `.worktreeinclude` (`_HASH_COMMENT_NAME`).
- `src/bakelib/spaces/base/_managed_content.py`, and a new template in `src/bakelib/spaces/base/managed/`.
- Unchanged: `managed/gitignore`, `_get_gitignore_lines()` and `src/bakelib/spaces/dvc/space.py`.
- This repo's own `.worktreeinclude` and `bake.lock`, written by `bake update-expected`.
- Docs: `docs/site/bakelib/managed-content.mdx`, `docs/site/bakelib/spaces.mdx`, `src/bake/bakebook/README.md`, and the `clean.md` and `managed-content.md` pages in `.agents/skills/verify-bakefile/features/`.

## Acceptance criteria

- [x] The default excludes of `bake clean` hold all seven patterns of today: `.env`, `.scratch`, `.local`, `*.local`, `*.local.*`, `.worktrees`, `.claude/worktrees`.
- [x] `bake mc sync` writes `.worktreeinclude` with the six default local files, sorted, and keeps the `repo` block on a second sync.
- [x] An entry a Space adds in `_get_local_files()` reaches both outputs.
- [x] The rendered file holds no clean-only pattern and, with `DvcSpace`, no `.dvc` or tracked data path.
- [x] Git ignores a sample of every listed file under the rendered `.gitignore`, which has not changed.
- [x] A one-line comment says why `fnox.local.toml` is listed beside `*.local.toml`.
- [x] A non-root bakebook writes no `.worktreeinclude`.
- [x] The docs cover each point under "Docs" in the spec.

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

- 2026-12-23, implement: built as the spec says. The header case is in `TestTemplates` of `tests/unit/bakelib/spaces/base/test_managed_content.py`, beside the other file types, not in `test_engine.py`. No worktree was created with Claude Code or Orca from the generated file; the spec's trial of 2026-12-22 is the evidence for what they copy.
