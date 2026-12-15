# Local files are missing in a linked git worktree

Status: needs-triage

Raised by the 2026-12-15 retro, from an agent-home run.

## Problem

A repo keeps some files only in the main checkout, gitignored on purpose: secrets, local config, scratch notes. `git worktree add` checks out tracked files only, so every linked worktree starts without them, and whatever reads them there fails or silently runs without them.

Seen once: `_project_root()` in `src/bakelib/refreshable_cache/fnox.py` stops at the worktree, which has no `fnox.local.toml`, so the `dvc-check` hook fails without the Bitwarden token until `BAKE_FNOX_CACHE_FILE` points at the main checkout's copy.

Likely, not seen yet:

- `.env`: `BakeSettings` (`src/bake/utils/settings.py`), the `Bakebook` settings (`src/bake/bakebook/bakebook.py`) and the launcher (`src/_bake_launcher/settings.py`) read `.env` from the current folder, so a worktree runs without those values and no error says so.
- `.claude/settings.local.json` and `.scratch/` are missing too.

## The local files are already listed twice

bake names the same family of files in two places, and the lists differ:

- `bake clean` default excludes, never deleted (`_get_default_exclude_patterns` in `src/bakelib/bakebooks/misc/clean.py`): `.env`, `.scratch`, `.local`, `*.local`, `*.local.*`.
- Managed `.gitignore` lines, never committed (`_get_gitignore_lines` in `src/bakelib/spaces/base/_managed_content.py`): `.env*`, `*.local.md`, `*.local.toml`, `.claude/settings.local.json`, `.claude/worktrees/`, `.playwright-mcp/`, `.scratch`, and the `.ssh` keys.

The clean list does not cause the worktree problem (`bake clean` acts inside one checkout); it is the same idea, "the developer's own local files", with no single definition.

## Options

1. **Readers fall back to the main checkout.** One helper resolves a local file in the worktree, else in the main checkout (from `git rev-parse --git-common-dir`). fnox and the `.env` loaders use it. Small; reads only; covers bake's own readers, not other tools.
2. **Worktree setup.** A step links or copies the local files from the main checkout into a new worktree, driven by one shared list of local files. Covers every tool. The same list could feed the clean excludes and the gitignore lines, so they stop drifting.

## Open questions

1. Which option, or both: 1 for bake's readers now, 2 later?
2. One shared list: which entries are local files to share with a worktree, which only to keep from `bake clean`, which only to gitignore? `.claude/worktrees/`, `.playwright-mcp/` and the `.ssh` keys are not files to share.
3. Link or copy? A link shares secrets and edits with the main checkout; a copy goes stale. `.scratch/` notes may need to stay per worktree.
4. Where option 2 runs: a bake command, a step of `setup-dev`, or the worktree tool's own hook (Orca, Claude Code). Check what each tool already offers before building one.
5. Does `.env` in a worktree fall back too, or is a missing `.env` there correct (a worktree with its own settings)?
6. A subfolder bakebook (MetaBakebook SubBakebooks) reads its own `.env`: does the fallback map the subfolder path into the main checkout?
